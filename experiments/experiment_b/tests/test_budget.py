import json

from se363_experiment_b.budget import EpochGuard, check_plan, load_campaign, parse_utc

T0 = parse_utc("2026-12-28T10:00:00Z")


def test_worst_case_plan_within_credit():
    plan = check_plan(load_campaign())
    assert plan["within_credit"] is True
    assert plan["worst_case_total_usd"] <= 5.4324


def test_campaign_caps_and_reserves():
    c = load_campaign()
    assert c["budget"]["credit_usd"] == 5.4324
    assert c["budget"]["max_price_usd_per_hour"] == 0.461
    assert sum(1 for r in c["roles"].values() if r.get("planned", True)) <= 4
    assert c["roles"]["gpu4_spare"]["cap_hours"] == 0


def test_guard_without_deadline_allows(monkeypatch):
    monkeypatch.delenv("SE363_DEADLINE_UTC", raising=False)
    monkeypatch.delenv("SE363_CONTROL_FILE", raising=False)
    assert EpochGuard(30, 15, clock=lambda: T0).check("inner", 1, []).allowed


def test_guard_uses_worst_case_before_first_epoch_and_measured_after():
    g = EpochGuard(40, 15, deadline_utc="2026-12-28T11:00:00Z", control_file="", clock=lambda: T0)
    assert g.check("inner", 1, []).allowed  # 15 + 40 = 55 min <= 60
    g2 = EpochGuard(40, 25, deadline_utc="2026-12-28T11:00:00Z", control_file="", clock=lambda: T0)
    assert not g2.check("inner", 1, []).allowed  # 25 + 40 > 60
    # measured epoch of 20 min x 1.05 + 40 > 60: refused before the next epoch
    assert not g.check("inner", 2, [600.0, 1200.0]).allowed


def test_guard_control_file(tmp_path):
    f = tmp_path / "control.json"
    f.write_text(json.dumps({"allow_new_epoch": False, "reason": "budget", "written_at": T0 - 10}))
    g = EpochGuard(10, 5, deadline_utc=None, control_file=str(f), clock=lambda: T0)
    assert not g.check("inner", 3, [60.0]).allowed
    f.write_text(json.dumps({"allow_new_epoch": True, "allow_refit": False, "written_at": T0 - 10}))
    assert g.check("inner", 3, [60.0]).allowed
    assert not g.check("refit", 1, [60.0], refit=True).allowed
    f.write_text(json.dumps({"allow_new_epoch": False, "written_at": T0 - 5000}))  # stale: ignored
    assert g.check("inner", 4, [60.0]).allowed
    assert len(g.log) == 4
