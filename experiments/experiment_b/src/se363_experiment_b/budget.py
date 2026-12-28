"""Budget control of the Experiment B GPU campaign (owner limit: the Vast credit of 2026-12-27, 5.4324 USD;
no top-up).

Two layers, so that an instance can never spend past its share even when the laptop is asleep:

1. **Static plan** (``configs/campaign.toml``): every instance role has a lifetime cap in hours; caps x the
   maximum accepted price + the Test reserve + the replacement reserve must not exceed the credit
   (:func:`check_plan`, also a unit test).
2. **Epoch guard on the instance** (:class:`EpochGuard`): before every new epoch (inner run and refit) the
   trainer checks that ``now + expected epoch time + tail`` stays before the instance deadline
   (``SE363_DEADLINE_UTC``, start + cap) and that the local scheduler's control file (if present and fresh)
   allows a new epoch. The tail covers export, Dev generation, packaging and download, so the artifacts can
   always be recovered within the cap. The expected epoch time is the longest measured epoch of this run
   (train + validation), or the configured worst case before the first epoch.
"""

from __future__ import annotations

import json
import os
import time
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CAMPAIGN = Path(__file__).resolve().parents[2] / "configs/campaign.toml"


def load_campaign(path: Path = CAMPAIGN) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def check_plan(campaign: dict[str, Any]) -> dict[str, Any]:
    """Worst case of the plan: every instance runs to its cap at the maximum accepted price."""
    b = campaign["budget"]
    price = float(b["max_price_usd_per_hour"])
    roles = campaign["roles"]
    rows = {name: round(float(r["cap_hours"]) * price, 4) for name, r in roles.items() if r.get("planned", True)}
    dev = round(sum(rows.values()), 4)
    total = round(dev + float(b["test_reserve_usd"]) + float(b["replacement_reserve_usd"]), 4)
    credit = float(b["credit_usd"])
    return {
        "price_usd_per_hour": price,
        "roles_usd_at_cap": rows,
        "dev_campaign_worst_case_usd": dev,
        "test_reserve_usd": float(b["test_reserve_usd"]),
        "replacement_reserve_usd": float(b["replacement_reserve_usd"]),
        "worst_case_total_usd": total,
        "credit_usd": credit,
        "margin_usd": round(credit - total, 4),
        "within_credit": total <= credit,
        "guard_usd": float(b["guard_usd"]),
    }


def parse_utc(value: str) -> float:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).timestamp()


@dataclass
class Decision:
    allowed: bool
    reason: str
    detail: dict[str, Any]


class EpochGuard:
    """Decides whether a new epoch may start. Without a deadline (local CPU smoke) every epoch is allowed."""

    def __init__(
        self,
        tail_minutes: float,
        worst_epoch_minutes: float,
        deadline_utc: str | None = None,
        control_file: str | None = None,
        control_max_age_s: float = 900,
        clock: Any = time.time,
    ) -> None:
        self.tail_s = 60 * float(tail_minutes)
        self.worst_epoch_s = 60 * float(worst_epoch_minutes)
        deadline_utc = deadline_utc if deadline_utc is not None else os.environ.get("SE363_DEADLINE_UTC")
        self.deadline = parse_utc(deadline_utc) if deadline_utc else None
        self.control_file = control_file if control_file is not None else os.environ.get("SE363_CONTROL_FILE")
        self.control_max_age_s = control_max_age_s
        self.clock = clock
        self.log: list[dict[str, Any]] = []

    def control(self) -> dict[str, Any] | None:
        if not self.control_file or not Path(self.control_file).exists():
            return None
        try:
            data = json.loads(Path(self.control_file).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"unreadable": True}
        data["age_s"] = self.clock() - float(data.get("written_at", 0))
        return data

    def check(self, phase: str, epoch: int, measured_epoch_s: list[float], refit: bool = False) -> Decision:
        now = self.clock()
        expected = max(measured_epoch_s) * 1.05 if measured_epoch_s else self.worst_epoch_s
        detail: dict[str, Any] = {
            "phase": phase,
            "epoch": epoch,
            "expected_epoch_s": round(expected, 1),
            "tail_s": self.tail_s,
            "at": round(now, 1),
        }
        decision = Decision(True, "allowed", detail)
        ctl = self.control()
        if ctl is not None:
            detail["control"] = {k: ctl.get(k) for k in ("allow_new_epoch", "allow_refit", "reason", "age_s")}
            fresh = not ctl.get("unreadable") and ctl["age_s"] <= self.control_max_age_s
            if fresh and ctl.get("allow_new_epoch") is False:
                decision = Decision(False, f"scheduler: {ctl.get('reason', 'no new epoch')}", detail)
            elif fresh and refit and ctl.get("allow_refit") is False:
                decision = Decision(False, f"scheduler: refit not allowed ({ctl.get('reason', '')})", detail)
            if fresh and ctl.get("deadline_utc"):
                self.deadline = min(self.deadline or float("inf"), parse_utc(ctl["deadline_utc"]))
        if decision.allowed and self.deadline is not None:
            detail["deadline_in_s"] = round(self.deadline - now, 1)
            if now + expected + self.tail_s > self.deadline:
                decision = Decision(False, "instance deadline: epoch + tail would pass the cap", detail)
        self.log.append({"allowed": decision.allowed, "reason": decision.reason, **detail})
        return decision
