"""A00: the Initial Baseline A0 (Qwen3-4B zero-shot, vLLM BF16) imported without new inference.

The canonical artifacts stay in ``data/phase3/initial_baseline/dev_vllm_bf16``; the run directory records
their digests (``predictions/SOURCE.json``) instead of copying predictions. The eval-v3 metrics are
recomputed from ``a0_predictions.jsonl`` and must equal the stored ``a0_metrics.json`` exactly."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from se363_nlp_core.io import iter_jsonl, sha256_file

from se363_experiment_a.data import RepoPaths
from se363_experiment_a.evaluation import evaluate
from se363_experiment_a.runs import verify_checksums

HEADER_KEYS = ("evaluation_version", "split", "protocol")


class BaselineMismatch(AssertionError):
    pass


def load_a0(root: Path) -> dict[str, Any]:
    base = RepoPaths(root).a0_baseline_dir
    bad = verify_checksums(base)
    if bad:
        raise BaselineMismatch(f"Initial Baseline artifacts changed: {bad}")
    files = [
        "a0_predictions.jsonl",
        "a0_metrics.json",
        "a0_raw_outputs.jsonl",
        "runtime_metrics.json",
        "run_manifest.json",
        "model_config.json",
        "a0_error_records.jsonl",
        "a0_article_metrics.jsonl",
    ]
    return {
        "dir": base,
        "predictions": {r["article_id"]: r for r in iter_jsonl(base / "a0_predictions.jsonl")},
        "metrics": json.loads((base / "a0_metrics.json").read_text(encoding="utf-8")),
        "raw": list(iter_jsonl(base / "a0_raw_outputs.jsonl")),
        "runtime": json.loads((base / "runtime_metrics.json").read_text(encoding="utf-8")),
        "manifest": json.loads((base / "run_manifest.json").read_text(encoding="utf-8")),
        "model_config": json.loads((base / "model_config.json").read_text(encoding="utf-8")),
        "errors": list(iter_jsonl(base / "a0_error_records.jsonl")),
        "article_rows": list(iter_jsonl(base / "a0_article_metrics.jsonl")),
        "source": {
            name: {"path": RepoPaths(root).rel(base / name), "sha256": sha256_file(base / name)} for name in files
        },
    }


def recompute_and_compare(a0: dict[str, Any], dataset: Any, ids: list[str], ev: Any) -> dict[str, Any]:
    """Recompute with the current evaluator; every stored value (metrics, per-article rows, error records)
    must be reproduced exactly."""
    metrics, rows, errors = evaluate(a0["predictions"], dataset, ids, ev)
    stored = {k: v for k, v in a0["metrics"].items() if k not in HEADER_KEYS}
    diff = sorted(k for k in set(stored) | set(metrics) if stored.get(k) != metrics.get(k))
    if diff:
        raise BaselineMismatch(f"recomputed A0 metrics differ from the stored ones: {diff}")
    if rows != a0["article_rows"]:
        raise BaselineMismatch("per-article rows differ")
    if errors != a0["errors"]:
        raise BaselineMismatch("error records differ")
    return {"metrics": metrics, "rows": rows, "errors": errors, "keys_compared": len(stored), "identical": True}


def article_latency(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-article sum of vLLM request latencies (queue-inclusive under batching: not wall time)."""
    acc: dict[str, float] = defaultdict(float)
    for r in raw:
        if r.get("latency_s") is not None:
            acc[r["article_id"]] += float(r["latency_s"])
    return [{"article_id": a, "seconds": round(s, 5)} for a, s in acc.items()]
