"""Completeness of a downloaded run (local, before its instance may be destroyed)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from se363_experiment_a.runs import verify_checksums

SIZES = {"inner_val": 184, "dev": 115}


def _count(path: Path) -> int:
    return sum(1 for x in path.read_text(encoding="utf-8").splitlines() if x.strip()) if path.exists() else -1


def check_run(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    m = json.loads((run_dir / "run_manifest.json").read_text())
    cfg = json.loads((run_dir / "config.json").read_text())
    eid, kind = m["experiment_id"], cfg["method"]["kind"]
    full = m["profile"] == "full"
    need: dict[str, int | None] = {"metrics/summary.json": None}
    if kind == "prompting":
        for split in cfg["data"]["eval_splits"]:
            need[f"predictions/{split}_predictions.jsonl"] = SIZES[split]
            need[f"predictions/{split}_raw_outputs.jsonl"] = None
            need[f"metrics/{split}_metrics.json"] = None
    elif kind == "posthoc_b06":  # B08/B09: Dev only
        need.update(
            {
                "predictions/dev_predictions.jsonl": 115,
                "predictions/dev_raw_outputs.jsonl": None,
                "metrics/dev_metrics.json": None,
                "metrics/dev_article_metrics.jsonl": 115,
                "metrics/context_budget.jsonl": None,
            }
        )
        if cfg["method"]["variant"] == "recovery":
            need["predictions/dev_pass2_predictions.jsonl"] = 115
            need["predictions/dev_candidate_log.jsonl"] = None
        else:
            need["predictions/dev_chunk_merge_log.jsonl"] = None
    elif kind == "bx01_verify":  # Extension BX01: Dev only
        need.update(
            {
                "predictions/dev_predictions.jsonl": 115,
                "predictions/dev_verifier_raw_outputs.jsonl": None,
                "predictions/dev_candidate_log.jsonl": None,
                "metrics/dev_metrics.json": None,
                "metrics/dev_article_metrics.jsonl": 115,
                "metrics/context_budget.jsonl": None,
            }
        )
    elif kind == "bx02_type_qlora":  # Extension BX02: inner-train training, Dev only
        need.update(
            {
                "predictions/dev_predictions.jsonl": 115,
                "predictions/dev_raw_outputs.jsonl": None,
                "predictions/dev_merge_log.jsonl": None,
                **{
                    f"predictions/dev_type_{t}_predictions.jsonl": 115
                    for t in (
                        "earnings",
                        "business_deal",
                        "legal_regulatory",
                        "product_operations",
                        "corporate_change",
                        "other",
                    )
                },
                "metrics/dev_metrics.json": None,
                "metrics/dev_article_metrics.jsonl": 115,
                "metrics/context_budget.jsonl": None,
                "metrics/training_summary_inner.json": None,
                "metrics/training_history.jsonl": None,
                "metrics/initial_val_loss.json": None,
                "metrics/init_adapter.json": None,
                "metrics/gpu_preflight.json": None,
                "metrics/artifact_verification.json": None,
                "logs/budget_guard.jsonl": None,
            }
        )
    else:
        summary = json.loads((run_dir / "metrics/summary.json").read_text())
        need.update(
            {
                "predictions/inner_dev_predictions.jsonl": 115,
                "predictions/inner_inner_val_predictions.jsonl": 184,
                "metrics/training_summary_inner.json": None,
                "metrics/training_history.jsonl": None,
                "metrics/refit_decision.json": None,
                "metrics/sft_pair_status.json": None,
                "metrics/gpu_preflight.json": None,
                "metrics/artifact_verification.json": None,
                "logs/budget_guard.jsonl": None,
            }
        )
        if summary["pair_status"]["refit_completed"]:
            need["predictions/refit_dev_predictions.jsonl"] = 115
            need["metrics/training_summary_refit.json"] = None
    rows = {}
    for rel, n in need.items():
        got = _count(run_dir / rel) if rel.endswith(".jsonl") else (1 if (run_dir / rel).exists() else -1)
        rows[rel] = {
            "present": got >= 0,
            "lines": got if rel.endswith(".jsonl") else None,
            "ok": got >= 0 and (n is None or not full or got == n),
        }
    bad = verify_checksums(run_dir)
    ok = m["status"] == ("completed" if full else "smoke_completed") and not bad and all(r["ok"] for r in rows.values())
    return {
        "experiment_id": eid,
        "run_id": m["run_id"],
        "status": m["status"],
        "checksums_ok": not bad,
        "files": rows,
        "passed": ok,
    }
