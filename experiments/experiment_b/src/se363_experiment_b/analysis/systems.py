"""Official Dev results of every Experiment B system, read from disk (no training, no inference).

The run of each system is fixed by rule, never by score:

* B00: the Phase 3.18 B0 run reused unchanged (``B00_zero_shot_reuse/import_record.json`` points to it; the file
  digests are re-checked).
* B01-B04, B07: the one completed ``full`` run of the experiment (an error if there is none or several).
* B05, B06: the ``_dev_official`` pair, variant fixed by ``pair_decision.json`` (refit) before scoring.
* B08, B09: post-hoc exploratory experiments on top of the B06 refit adapter (owner 2026-12-28), the one completed
  ``full`` run each. They are listed in ``POSTHOC_IDS``, not in ``IDS`` (the B00-B07 + B05-R matrix).
* B05R: the post-hoc repair, ``_dev_posthoc/B05R`` (variant following the same pair rule). Kept separate from
  B05, which stays in every table with its original result.

Smoke and gpu_smoke runs are never read. Metrics are the evaluator's (eval-v3) files as written at scoring time;
:func:`rescore_check` re-runs the unchanged evaluator on the stored predictions and compares the counts."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_experiment_a.runs import verify_checksums
from se363_nlp_core.io import iter_jsonl, sha256_file

# (id, display, family, approach) in report order. Family drives colour (one hue per family, never per rank).
SYSTEMS: tuple[tuple[str, str, str, str], ...] = (
    ("B00", "B00 zero-shot (B0 reuse)", "baseline", "Qwen3-4B zero-shot, Phase 3.18 B0 run reused"),
    ("B01", "B01 zero-shot low temp", "prompting", "Qwen3-4B zero-shot, temperature 0.2"),
    ("B02", "B02 few-shot fixed", "prompting", "Qwen3-4B, 3 fixed Train demonstrations"),
    ("B03", "B03 few-shot retrieval", "prompting", "Qwen3-4B, 3 retrieved Train demonstrations (E5)"),
    ("B04", "B04 NER-assisted", "prompting", "Qwen3-4B zero-shot + A06 COMPANY candidates"),
    ("B07", "B07 evidence-first", "prompting", "Qwen3-4B, pass 1 evidence, pass 2 events"),
    ("B05", "B05 ViT5 SFT", "sft", "ViT5-base full fine-tuning, D2 tokenizer (new rows)"),
    ("B05R", "B05-R ViT5 SFT repair", "repair", "B05 with sentinel ids for added characters (post-hoc)"),
    ("B06", "B06 Qwen3 QLoRA", "sft", "Qwen3-4B QLoRA SFT"),
    ("B08", "B08 chunked B06 (post-hoc)", "posthoc", "B06 refit adapter on 1,024/200-token chunks"),
    ("B09", "B09 B06 + recovery pass (post-hoc)", "posthoc", "B06 refit + second pass for missing events"),
    (
        "B06I",
        "B06 inner-train adapter (diagnostic)",
        "extension",
        "B06 adapter trained on inner-train only (not official)",
    ),
    (
        "BX01",
        "BX01 B06 + verified B03 candidates",
        "extension",
        "B06 refit + B03 events accepted by a Qwen3-4B verifier",
    ),
    ("BX02", "BX02 event-type-conditioned QLoRA", "extension", "B06 inner adapter + per-type QLoRA, six requests"),
)
POSTHOC_IDS = ("B08", "B09")
# Experiment B Extension (owner 2026-12-28, after the Final Test): Train/Dev only. B06I is the B06 inner adapter's
# Dev predictions (written by the B06 run, scored here with eval-v3 as a diagnostic reference for BX02).
EXTENSION_IDS = ("B06I", "BX01", "BX02")
IDS = tuple(s[0] for s in SYSTEMS if s[0] not in POSTHOC_IDS + EXTENSION_IDS)
ALL_IDS = IDS + POSTHOC_IDS
DISPLAY = {s[0]: s[1] for s in SYSTEMS}
FAMILY = {s[0]: s[2] for s in SYSTEMS}
APPROACH = {s[0]: s[3] for s in SYSTEMS}
DIRS = {
    "B00": "B00_zero_shot_reuse",
    "B01": "B01_zero_shot_low_temp",
    "B02": "B02_fewshot_fixed",
    "B03": "B03_fewshot_retrieval",
    "B04": "B04_ner_assisted",
    "B05": "B05_vit5_sft",
    "B05R": "B05R_vit5_sft_repair",
    "B06": "B06_qwen3_qlora",
    "B07": "B07_evidence_first",
    "B08": "B08_chunk_based_qlora",
    "B09": "B09_missing_event_recovery",
    "B06I": "B06_qwen3_qlora",
    "BX01": "BX01_hybrid_event_verification",
    "BX02": "BX02_event_type_conditioned_qlora",
}
PROMPTING = ("B01", "B02", "B03", "B04", "B07")
SFT = ("B05", "B05R", "B06")


class ResultsError(RuntimeError):
    pass


@dataclass
class System:
    eid: str
    display: str
    family: str
    approach: str
    kind: str  # import | full | full (post-hoc)
    variant: str | None  # refit | inner | None (prompting)
    post_hoc: bool
    run_dir: Path | None
    run_id: str | None
    metrics: dict[str, Any]
    article_rows: list[dict[str, Any]]
    predictions: dict[str, dict[str, Any]]
    sources: dict[str, str] = field(default_factory=dict)  # name -> path (relative to the repo root)
    summary: dict[str, Any] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)
    manifest: dict[str, Any] = field(default_factory=dict)


def outputs(root: Path) -> Path:
    return Path(root) / "experiments/outputs/experiment_b"


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _rel(root: Path, path: Path) -> str:
    path = Path(path)
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def official_run_dir(root: Path, eid: str) -> Path:
    """The single completed full run of ``eid`` (smoke / gpu_smoke / failed runs are ignored)."""
    found = []
    for d in sorted((outputs(root) / DIRS[eid]).glob("run_*-full")):
        m = d / "run_manifest.json"
        if m.exists() and _json(m).get("status") == "completed":
            found.append(d)
    if len(found) != 1:
        raise ResultsError(f"{eid}: expected one completed full run, found {[d.name for d in found]}")
    return found[0]


def _by_id(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["article_id"]: dict(r) for r in rows}


def _load_b00(root: Path) -> System:
    rec = _json(outputs(root) / DIRS["B00"] / "import_record.json")
    src = Path(root) / rec["source"]
    for name, digest in rec["source_files_sha256"].items():
        if sha256_file(src / name) != digest:
            raise ResultsError(f"B00 source file changed since import: {name}")
    return System(
        "B00",
        DISPLAY["B00"],
        FAMILY["B00"],
        APPROACH["B00"],
        "import",
        None,
        False,
        None,
        None,
        metrics=_json(src / "b0_metrics.json"),
        article_rows=list(iter_jsonl(src / "b0_article_metrics.jsonl")),
        predictions=_by_id(iter_jsonl(src / "b0_predictions.jsonl")),
        sources={
            "import_record": _rel(root, outputs(root) / DIRS["B00"] / "import_record.json"),
            "metrics": _rel(root, src / "b0_metrics.json"),
            "article_metrics": _rel(root, src / "b0_article_metrics.jsonl"),
            "predictions": _rel(root, src / "b0_predictions.jsonl"),
        },
        summary={"import_record": rec},
    )


def _load_run(root: Path, eid: str) -> System:
    run = official_run_dir(root, eid)
    bad = verify_checksums(run)
    if bad:
        raise ResultsError(f"{eid}: run checksums differ: {bad[:5]}")
    manifest = _json(run / "run_manifest.json")
    post_hoc = eid in POSTHOC_IDS + EXTENSION_IDS
    return System(
        eid,
        DISPLAY[eid],
        FAMILY[eid],
        APPROACH[eid],
        "full (extension)" if eid in EXTENSION_IDS else ("full (post-hoc)" if post_hoc else "full"),
        {"BX02": "inner adapter + BX02 training", "BX01": "refit adapter + verifier"}.get(
            eid, "refit adapter" if post_hoc else None
        ),
        post_hoc,
        run,
        manifest["run_id"],
        metrics=_json(run / "metrics/dev_metrics.json"),
        article_rows=list(iter_jsonl(run / "metrics/dev_article_metrics.jsonl")),
        predictions=_by_id(iter_jsonl(run / "predictions/dev_predictions.jsonl")),
        sources={
            "run": _rel(root, run),
            "metrics": _rel(root, run / "metrics/dev_metrics.json"),
            "article_metrics": _rel(root, run / "metrics/dev_article_metrics.jsonl"),
            "predictions": _rel(root, run / "predictions/dev_predictions.jsonl"),
        },
        summary=_json(run / "metrics/summary.json"),
        config=_json(run / "config.json"),
        manifest=manifest,
    )


def _load_sft(root: Path, eid: str) -> System:
    if eid == "B05R":
        scored = outputs(root) / "_dev_posthoc/B05R"
        decision = _json(scored / "decision.json")
        variant = decision["official_variant"]
        mdir = scored / variant
    else:
        scored = outputs(root) / "_dev_official"
        decision = _json(scored / "pair_decision.json")
        variant = decision["official_variant"]
        mdir = scored / eid
    bad = verify_checksums(scored)
    if bad:
        raise ResultsError(f"{eid}: scored Dev files changed: {bad[:5]}")
    metrics = _json(mdir / "dev_metrics.json")
    # ``run`` was recorded as given on the command line (for B05/B06 relative to experiments/experiment_b)
    run = official_run_dir(root, eid)
    if Path(metrics["run"]).name != run.name or Path(metrics["run"]).parent.name != DIRS[eid]:
        raise ResultsError(f"{eid}: scored run {metrics['run']} is not the official run {run.name}")
    bad = verify_checksums(run)
    if bad:
        raise ResultsError(f"{eid}: run checksums differ: {bad[:5]}")
    manifest = _json(run / "run_manifest.json")
    preds = run / f"predictions/{variant}_dev_predictions.jsonl"
    return System(
        eid,
        DISPLAY[eid],
        FAMILY[eid],
        APPROACH[eid],
        "full (post-hoc)" if eid == "B05R" else "full",
        variant,
        eid == "B05R",
        run,
        manifest["run_id"],
        metrics=metrics,
        article_rows=list(iter_jsonl(mdir / "dev_article_metrics.jsonl")),
        predictions=_by_id(iter_jsonl(preds)),
        sources={
            "run": _rel(root, run),
            "decision": _rel(root, scored / ("decision.json" if eid == "B05R" else "pair_decision.json")),
            "metrics": _rel(root, mdir / "dev_metrics.json"),
            "article_metrics": _rel(root, mdir / "dev_article_metrics.jsonl"),
            "predictions": _rel(root, preds),
        },
        summary=_json(run / "metrics/summary.json"),
        config=_json(run / "config.json"),
        manifest=manifest,
    )


def _load_b06_inner(root: Path) -> System:
    """B06's inner-train adapter on Dev (predictions written by the official B06 run, never scored officially):
    scored here with eval-v3 for the controlled BX02 comparison. Diagnostic, not a model-selection result."""
    from se363_experiment_a.data import load_repo

    from se363_experiment_b.evaluate import score
    from se363_experiment_b.runner import b0_config

    run = official_run_dir(root, "B06")
    bad = verify_checksums(run)
    if bad:
        raise ResultsError(f"B06: run checksums differ: {bad[:5]}")
    preds_path = run / "predictions/inner_dev_predictions.jsonl"
    preds = list(iter_jsonl(preds_path))
    ds = load_repo(root)
    metrics, rows, _ = score(preds, ds, [p["article_id"] for p in preds], b0_config(root).evaluation)
    manifest = _json(run / "run_manifest.json")
    return System(
        "B06I",
        DISPLAY["B06I"],
        FAMILY["B06I"],
        APPROACH["B06I"],
        "full (diagnostic variant)",
        "inner",
        True,
        run,
        manifest["run_id"],
        metrics={"articles": len(preds), **metrics},
        article_rows=rows,
        predictions=_by_id(preds),
        sources={"run": _rel(root, run), "predictions": _rel(root, preds_path), "scored": "in memory (eval-v3)"},
        summary=_json(run / "metrics/summary.json"),
        config=_json(run / "config.json"),
        manifest=manifest,
    )


def load_systems(root: Path, ids: Sequence[str] = IDS) -> dict[str, System]:
    out = {}
    for eid in ids:
        if eid == "B06I":
            out[eid] = _load_b06_inner(root)
        elif eid == "B00":
            out[eid] = _load_b00(root)
        elif eid in SFT:
            out[eid] = _load_sft(root, eid)
        else:
            out[eid] = _load_run(root, eid)
    for s in out.values():
        if s.metrics.get("articles") != 115 or len(s.article_rows) != 115:
            raise ResultsError(f"{s.eid}: expected 115 Dev articles")
    return out


def rescore_check(systems: Mapping[str, System], dataset: Any, ev: Any) -> list[dict[str, Any]]:
    """Re-run the unchanged evaluator on each system's stored Dev predictions: the typed and detection counts
    and the headline F1 must equal the stored official metrics (provenance check; nothing is overwritten)."""
    from se363_experiment_b.evaluate import score

    ids = dataset.ids("dev")
    rows = []
    for s in systems.values():
        m, _, _ = score(s.predictions, dataset, ids, ev)
        same = all(
            m[b][k] == s.metrics[b][k]
            for b in ("typed_event_micro", "event_detection_micro")
            for k in ("tp", "fp", "fn", "f1")
        )
        rows.append(
            {
                "experiment_id": s.eid,
                "stored_typed_f1": s.metrics["typed_event_micro"]["f1"],
                "rescored_typed_f1": m["typed_event_micro"]["f1"],
                "stored_tp_fp_fn": [s.metrics["typed_event_micro"][k] for k in ("tp", "fp", "fn")],
                "rescored_tp_fp_fn": [m["typed_event_micro"][k] for k in ("tp", "fp", "fn")],
                "identical": bool(same),
            }
        )
    return rows
