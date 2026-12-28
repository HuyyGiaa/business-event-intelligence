"""B00 import and the official B05/B06 Dev scoring.

Pair rule (owner, 2026-12-27, fixed before training): B05 and B06 are compared either both refit on all 920
Train articles or both with their inner-train checkpoints. The rule reads only the completion status written
by the two runs (``metrics/sft_pair_status.json``); no Dev score of B05/B06 exists before it is applied, and
only the official pair is scored."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from se363_experiment_a.data import load_repo
from se363_experiment_a.runs import verify_checksums
from se363_nlp_core.io import iter_jsonl, sha256_file

from se363_experiment_b.evaluate import headline, score
from se363_experiment_b.runner import b0_config
from se363_experiment_b.runs import outputs_root

B00_DIR = "data/phase3/initial_baseline/dev_vllm_bf16"


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _sums(directory: Path) -> None:
    lines = [
        f"{sha256_file(p)}  {p.relative_to(directory).as_posix()}"
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p.name != "SHA256SUMS"
    ]
    (directory / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def import_b00(root: Path) -> dict[str, Any]:
    src = root / B00_DIR
    bad = verify_checksums(src)
    if bad:
        raise ValueError(f"B00 artifacts differ from their SHA256SUMS: {bad}")
    metrics = json.loads((src / "b0_metrics.json").read_text(encoding="utf-8"))
    out = outputs_root(root) / "B00_zero_shot_reuse"
    record = {
        "experiment_id": "B00",
        "kind": "import",
        "source": B00_DIR,
        "source_checksums_ok": True,
        "source_files_sha256": {p.name: sha256_file(p) for p in sorted(src.iterdir()) if p.name.startswith("b0_")},
        "config_sha256": sha256_file(root / "experiments/initial_baseline/configs/baseline_v1_vllm.toml"),
        "split": "dev",
        "dev": headline(metrics),
        "note": "Phase 3.18 B0 run reused unchanged (no Dev inference repeated); no inner-val run exists for B00",
    }
    _write(out / "import_record.json", record)
    _sums(out)
    return record


def score_pair(
    root: Path, b05_run: Path, b06_run: Path, official: Path | None = None, dataset: Any = None
) -> dict[str, Any]:
    status = {}
    for eid, run in (("B05", b05_run), ("B06", b06_run)):
        bad = verify_checksums(run)
        if bad:
            raise ValueError(f"{eid} run checksums differ: {bad}")
        manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
        if manifest["experiment_id"] != eid or manifest["status"] != "completed" or manifest["profile"] != "full":
            raise ValueError(f"{run} is not a completed full {eid} run")
        status[eid] = json.loads((run / "metrics/sft_pair_status.json").read_text(encoding="utf-8"))
    variant = "refit" if all(s["refit_completed"] for s in status.values()) else "inner"
    decision = {
        "official_variant": variant,
        "status": status,
        "rule": "refit for both if both refits completed, else inner-train for both (decided before scoring)",
    }
    official = official or outputs_root(root) / "_dev_official"
    if (official / "pair_decision.json").exists():
        raise FileExistsError("the pair decision exists already (decided once)")
    _write(official / "pair_decision.json", decision)
    ds = dataset or load_repo(root)
    ev = b0_config(root).evaluation
    results = {}
    for eid, run in (("B05", b05_run), ("B06", b06_run)):
        preds = list(iter_jsonl(run / f"predictions/{variant}_dev_predictions.jsonl"))
        if [p["article_id"] for p in preds] != ds.ids("dev"):
            raise ValueError(f"{eid}: Dev predictions do not cover the Dev ids in order")
        metrics, rows, errors = score(preds, ds, ds.ids("dev"), ev)
        d = official / eid
        _write(
            d / "dev_metrics.json",
            {
                "evaluation_version": ev.version,
                "split": "dev",
                "variant": variant,
                "run": str(run.relative_to(root)) if run.is_relative_to(root) else str(run),
                **metrics,
            },
        )
        with (d / "dev_article_metrics.jsonl").open("w", encoding="utf-8") as h:
            for r in rows:
                h.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        results[eid] = headline(metrics)
    _write(official / "summary.json", {"official_variant": variant, "dev": results})
    _sums(official)
    return {"official_variant": variant, "dev": results}


def score_posthoc(
    root: Path, run: Path, eid: str = "B05R", out: Path | None = None, dataset: Any = None
) -> dict[str, Any]:
    """Dev scoring of a post-hoc repair run (B05-R, owner 2026-12-28), outside ``_dev_official`` (left untouched).
    The variant follows the B05/B06 pair decision already on disk (refit) when the repair run completed its refit,
    else inner; the other variant is scored too and labelled non-official."""
    bad = verify_checksums(run)
    if bad:
        raise ValueError(f"{eid} run checksums differ: {bad}")
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    if manifest["experiment_id"] != eid or manifest["status"] != "completed" or manifest["profile"] != "full":
        raise ValueError(f"{run} is not a completed full {eid} run")
    pair = json.loads((outputs_root(root) / "_dev_official/pair_decision.json").read_text(encoding="utf-8"))
    status = json.loads((run / "metrics/sft_pair_status.json").read_text(encoding="utf-8"))
    variant = (
        pair["official_variant"] if (pair["official_variant"] == "inner" or status["refit_completed"]) else "inner"
    )
    out = out or outputs_root(root) / "_dev_posthoc" / eid
    if (out / "decision.json").exists():
        raise FileExistsError(f"{out} is scored already")
    _write(
        out / "decision.json",
        {
            "experiment_id": eid,
            "post_hoc": True,
            "official_variant": variant,
            "pair_decision_variant": pair["official_variant"],
            "status": status,
            "note": "post-hoc repair of B05 decided after the B05 Dev result; not part of the B00-B07 matrix; "
            "B05 original results stay in _dev_official",
        },
    )
    ds = dataset or load_repo(root)
    ev = b0_config(root).evaluation
    results = {}
    for v in ("refit", "inner"):
        path = run / f"predictions/{v}_dev_predictions.jsonl"
        if not path.exists():
            continue
        preds = list(iter_jsonl(path))
        if [p["article_id"] for p in preds] != ds.ids("dev"):
            raise ValueError(f"{eid} {v}: Dev predictions do not cover the Dev ids in order")
        metrics, rows, _ = score(preds, ds, ds.ids("dev"), ev)
        d = out / v
        _write(
            d / "dev_metrics.json",
            {
                "evaluation_version": ev.version,
                "split": "dev",
                "variant": v,
                "official": v == variant,
                "run": str(run.relative_to(root)),
                **metrics,
            },
        )
        with (d / "dev_article_metrics.jsonl").open("w", encoding="utf-8") as h:
            for r in rows:
                h.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        results[v] = headline(metrics)
    _write(out / "summary.json", {"experiment_id": eid, "official_variant": variant, "dev": results})
    _sums(out)
    return {"official_variant": variant, "dev": results}
