"""Steps shared by the Experiment A notebooks. Each notebook calls them in order and shows the intermediate
results; experiment-specific logic (model, adapter, objective) stays visible in the notebook or in the
recipe modules.

Run kinds: ``full`` (GPU profile, comparable), ``smoke`` (CPU/tiny subset, never comparable), ``import``
(A00: existing Initial Baseline artifacts, no inference)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_experiment_a import config as config_mod
from se363_experiment_a import figures
from se363_experiment_a.data import Dataset, load_dataset, repo_root
from se363_experiment_a.evaluation import evaluate, headline, strict_macro_prf
from se363_experiment_a.runs import Run

SUMMARY = "metrics/summary.json"


@dataclass
class Context:
    root: Path
    cfg: dict[str, Any]
    dataset: Dataset
    ev: Any
    run: Run
    train_ids: list[str]
    dev_ids: list[str]
    device: Any = None
    notes: list[str] = field(default_factory=list)

    @property
    def profile(self) -> str:
        return self.cfg["_meta"]["profile"]

    @property
    def title(self) -> str:
        e = self.cfg["experiment"]
        suffix = {"smoke": " [SMOKE TEST: not a result]", "gpu_smoke": " [GPU SMOKE TEST: not a result]"}.get(
            self.profile, ""
        )
        return f"{e['id']} {e['display_name'] if 'display_name' in e else e['name']}{suffix}"


def start(
    config_path: str | Path,
    profile: str | None = None,
    kind: str | None = None,
    not_applicable: Mapping[str, str] | None = None,
) -> Context:
    """Load the configuration and Train/Dev data (digests verified), and open a new run directory
    (or resume ``SE363_RESUME_RUN_ID``)."""
    from se363_experiment_a.evaluation import eval_config

    root = repo_root()
    cfg = config_mod.load(Path(config_path) if Path(config_path).is_absolute() else root / config_path, profile)
    dataset = load_dataset(cfg.get("data", {}).get("source", "auto"))
    ev = eval_config(root)
    d = cfg.get("data", {})
    train_ids = dataset.subset("train", d.get("limit_train"))
    dev_ids = dataset.subset("dev", d.get("limit_dev"))
    kind = kind or ("full" if cfg["_meta"]["profile"] == "full" else "smoke")
    resume_id = os.environ.get("SE363_RESUME_RUN_ID")
    info = {
        **dataset.describe(),
        "train_used": len(train_ids),
        "dev_used": len(dev_ids),
        "evaluation_version": ev.version,
    }
    run = Run.create(
        root, cfg, kind, run_id=resume_id, resume=bool(resume_id), dataset=info, not_applicable=not_applicable
    )
    if run.manifest["status"] == "created":
        run.set_status("running")
    return Context(root, cfg, dataset, ev, run, train_ids, dev_ids)


def device(ctx: Context) -> Any:
    from se363_experiment_a import gpu

    hw = ctx.cfg.get("hardware", {})
    ctx.device = gpu.resolve_device(
        hw.get("device", "cuda"), allow_cpu=ctx.profile == "smoke" and hw.get("allow_cpu", False)
    )
    report = gpu.device_report(ctx.device)
    ctx.run.write_json("logs/device.json", report)
    return ctx.device


def write_alignment(ctx: Context, name: str, report: Mapping[str, Any]) -> dict[str, Any]:
    """Alignment counts go to metrics/; the lost spans (with article text) go to predictions/ (not versioned)."""
    report = dict(report)
    lost = report.pop("lost_spans", [])
    ctx.run.write_json(f"metrics/alignment_{name}.json", report)
    if lost:
        ctx.run.write_jsonl(f"predictions/alignment_lost_spans_{name}.jsonl", lost)
    return report


def preflight(ctx: Context, step: Any) -> dict[str, Any]:
    """GPU memory probe on the largest training batch before any full training (skipped on CPU, recorded)."""
    from se363_experiment_a import gpu

    budget = float(ctx.cfg.get("hardware", {}).get("gpu_memory_budget_gib", 22.0))
    if ctx.device.type != "cuda":
        result = {"measured": False, "note": "N/A: CPU smoke run; the probe runs on the GPU before full training"}
    else:
        result = gpu.memory_probe(step, ctx.device, budget)
    ctx.run.write_json("metrics/gpu_preflight.json", result)
    return result


def train(ctx: Context, recipe: Any) -> dict[str, Any]:
    from se363_experiment_a.training import TrainConfig, Trainer

    tcfg = TrainConfig.from_dict(ctx.cfg["training"])

    def score(predictions: Mapping[str, Any]) -> dict[str, Any]:
        return evaluate(predictions, ctx.dataset, ctx.dev_ids, ctx.ev)[0]

    trainer = Trainer(recipe, tcfg, ctx.run, ctx.device, score)
    summary = trainer.fit(resume=bool(os.environ.get("SE363_RESUME_RUN_ID")))
    hourly = ctx.cfg.get("hardware", {}).get("gpu_hourly_usd")
    summary["training_cost_usd"] = (
        round(summary["training_seconds_measured"] / 3600 * float(hourly), 4)
        if hourly and ctx.device.type == "cuda"
        else None
    )
    summary["training_cost_note"] = (
        "measured training time x configured hourly price"
        if summary["training_cost_usd"] is not None
        else "N/A: no GPU price for this run (CPU smoke or price not set)"
    )
    ctx.run.write_json("metrics/training_summary.json", summary)
    return summary


def timed_predictions(
    predict_one: Any, ids: Sequence[str], device: Any = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Predict article by article to measure per-article latency (synchronised on CUDA)."""
    import torch

    preds: dict[str, Any] = {}
    timing = []
    for aid in ids:
        if device is not None and getattr(device, "type", "") == "cuda":
            torch.cuda.synchronize()
        t = time.perf_counter()
        preds.update(predict_one(aid))
        if device is not None and getattr(device, "type", "") == "cuda":
            torch.cuda.synchronize()
        timing.append({"article_id": aid, "seconds": round(time.perf_counter() - t, 5)})
    return preds, timing


def latency_stats(timing: Sequence[Mapping[str, Any]], unit: str = "article") -> dict[str, Any]:
    vals = sorted(float(t["seconds"]) for t in timing if t.get("seconds") is not None)
    if not vals:
        return {"measured": False}

    def pct(q: float) -> float:
        return round(vals[min(len(vals) - 1, int(q * len(vals)))], 5)

    total = sum(vals)
    return {
        "measured": True,
        "unit": unit,
        "n": len(vals),
        "mean_s": round(total / len(vals), 5),
        "p50_s": pct(0.5),
        "p95_s": pct(0.95),
        "max_s": round(vals[-1], 5),
        "total_s": round(total, 3),
        "throughput_per_s": round(len(vals) / total, 4) if total else None,
    }


def final_evaluation(
    ctx: Context,
    predictions: Mapping[str, Mapping[str, Any]],
    timing: Sequence[Mapping[str, Any]] | None = None,
    extra: Mapping[str, Any] | None = None,
    write_predictions: bool = True,
    latency_definition: str = "per-article wall time, one article at a time",
) -> dict[str, Any]:
    """eval-v3 on Dev, written in the standard layout."""
    metrics, rows, errors = evaluate(predictions, ctx.dataset, ctx.dev_ids, ctx.ev)
    ctx.run.write_json("metrics/dev_metrics.json", {"evaluation_version": ctx.ev.version, "split": "dev", **metrics})
    ctx.run.write_jsonl("metrics/dev_article_metrics.jsonl", rows)
    if write_predictions:
        ctx.run.write_jsonl(
            "predictions/dev_predictions.jsonl", [predictions[a] for a in ctx.dev_ids if a in predictions]
        )
        ctx.run.write_jsonl("predictions/dev_error_records.jsonl", errors)
    if timing:
        ctx.run.write_jsonl("metrics/dev_latency.jsonl", timing)
    lat = latency_stats(timing or [])
    if lat.get("measured"):
        lat["definition"] = latency_definition
    ctx.run.write_json("metrics/dev_latency_summary.json", lat)
    return {
        "metrics": metrics,
        "headline": {**headline(metrics), **strict_macro_prf(metrics)},
        "latency": lat,
        **(dict(extra) if extra else {}),
    }


def export_figures(
    ctx: Context,
    metrics: Mapping[str, Any],
    predictions: Mapping[str, Any],
    timing: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    figures.setup()
    fig_dir = ctx.run.dir / "figures"
    n = len(ctx.dev_ids)
    out: dict[str, Any] = {
        "per_label_prf": figures.per_label_prf(
            metrics, f"{ctx.title}: Dev strict P/R/F1 per label ({n} articles)", fig_dir
        ),
        "strict_vs_overlap": figures.strict_vs_overlap(
            metrics, f"{ctx.title}: strict vs overlap F1 (Dev, {n} articles)", fig_dir
        ),
        "prediction_distribution": figures.prediction_distribution(
            predictions, ctx.dataset.references, ctx.dev_ids, f"{ctx.title}: gold vs predicted mentions (Dev)", fig_dir
        ),
    }
    lat = figures.latency_distribution(
        [t["seconds"] for t in timing or []], "article", f"{ctx.title}: Dev inference latency per article", fig_dir
    )
    out["latency"] = lat if lat else "N/A: no per-article latency measured"
    hist_p = ctx.run.dir / "metrics/training_history.jsonl"
    steps_p = ctx.run.dir / "logs/train_steps.jsonl"
    if hist_p.exists():
        hist = [json.loads(x) for x in hist_p.read_text().splitlines()]
        steps = [json.loads(x) for x in steps_p.read_text().splitlines()] if steps_p.exists() else []
        out["training"] = figures.training_curves(hist, steps, ctx.title, fig_dir)
    ctx.run.record("figures", out)
    return out


def finish(
    ctx: Context,
    result: Mapping[str, Any],
    model_info: Mapping[str, Any],
    training: Mapping[str, Any] | None,
    package: bool = True,
) -> dict[str, Any]:
    """Write ``metrics/summary.json`` (what A09 reads), close the run with checksums, package it."""
    e = ctx.cfg["experiment"]
    status = (
        "completed"
        if ctx.run.manifest["kind"] == "full"
        else ("imported" if ctx.run.manifest["kind"] == "import" else "smoke_completed")
    )
    summary = {
        "experiment_id": e["id"],
        "experiment_name": e["name"],
        "approach": e["approach"],
        "architecture": e["architecture"],
        "run_id": ctx.run.manifest["run_id"],
        "kind": ctx.run.manifest["kind"],
        "status": status,
        "comparable": ctx.run.manifest["comparable"],
        "split": "dev",
        "dev_articles": len(ctx.dev_ids),
        "train_articles": len(ctx.train_ids) if training else 0,
        "evaluation_version": ctx.ev.version,
        "dev": result["headline"],
        "latency": result.get("latency"),
        "cost": inference_cost(ctx, result),
        "model": dict(model_info),
        "training": dict(training) if training else None,
        "measured_vs_estimated": "every number in this file is measured in this run",
    }
    if status == "smoke_completed":
        summary["warning"] = "smoke test on a tiny subset and/or random-init model: NOT an experimental result"
    ctx.run.write_json(SUMMARY, summary)
    ctx.run.close(status)
    # Under the notebook runner (SE363_RUNNER=1) the executed notebook is copied in first, then the runner
    # refreshes SHA256SUMS and packages; an interactive session packages here.
    if package and os.environ.get("SE363_RUNNER") != "1":
        ctx.run.package()
    return summary


def inference_cost(ctx: Context, result: Mapping[str, Any]) -> dict[str, Any]:
    """Dev inference cost per 1,000 articles from measured time x configured GPU price (N/A otherwise)."""
    cost = dict(result.get("cost") or {})
    n = len(ctx.dev_ids)
    hourly = ctx.cfg.get("hardware", {}).get("gpu_hourly_usd")
    lat = result.get("latency") or {}
    if cost.get("per_1000_articles_usd") is None and cost.get("generation_cost_usd") is not None and n:
        secs = cost.get("generation_seconds_measured")
        raw = secs / 3600 * float(hourly) if secs is not None and hourly else cost["generation_cost_usd"]
        cost["per_1000_articles_usd"] = round(raw / n * 1000, 4)
        cost["per_1000_basis"] = "measured Dev generation wall time x hourly price, scaled to 1,000 articles"
    elif cost.get("per_1000_articles_usd") is None:
        on_gpu = ctx.device is not None and getattr(ctx.device, "type", None) == "cuda"
        if on_gpu and hourly and lat.get("measured"):
            cost["per_1000_articles_usd"] = round(lat["mean_s"] * 1000 / 3600 * float(hourly), 4)
            cost["per_1000_basis"] = "mean measured per-article wall time (one article at a time) x hourly price"
        else:
            cost["per_1000_articles_usd"] = None
            cost["per_1000_basis"] = "N/A: not measured on a priced GPU (CPU smoke or no price)"
    return cost


def fail(ctx: Context, exc: BaseException) -> None:
    ctx.run.close("failed", error=f"{type(exc).__name__}: {exc}")


VNCORENLP_COMMIT = "62bbc58fe5d113c898eae112656be97dcf50b3a0"


def segmentation_cache_path(root: Path) -> Path:
    bundle = os.environ.get("SE363_DATA_BUNDLE")
    if bundle:
        return Path(bundle) / "segmentation/vncorenlp_train_dev.jsonl"
    return root / "data/phase3/experiment_a/segmentation/vncorenlp_train_dev.jsonl"


def make_segmenter(ctx: Context) -> Any:
    """``regex`` (GLiNER splitter) or ``vncorenlp`` (RDRSegmenter + edge-punctuation split, cached)."""
    return segmenter_for(ctx.cfg, ctx.root)


def segmenter_for(cfg: Mapping[str, Any], root: Path, cache_path: Path | None = None) -> Any:
    """The configured segmenter; ``cache_path`` selects another VnCoreNLP cache (the Test cache)."""
    from se363_experiment_a.adapters.word_tagging import RegexSegmenter, VnCoreNLPSegmenter

    kind = cfg["adapter"]["segmenter"]
    if kind == "regex":
        return RegexSegmenter()
    if kind == "vncorenlp":
        jar = root / f"data/models/vncorenlp/{VNCORENLP_COMMIT}/VnCoreNLP-1.2.jar"
        return VnCoreNLPSegmenter(jar if jar.exists() else None, cache_path or segmentation_cache_path(root))
    raise ValueError(f"unknown segmenter {kind!r}")


def word_tag_diagnostics(docs: Sequence[Any], predictions: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Word-level tag accuracy of the predictions re-tagged on the adapter's words (diagnostic only)."""
    from se363_experiment_a.bio import spans_to_bio
    from se363_experiment_a.evaluation import token_diagnostics

    gold, pred = [], []
    for d in docs:
        if d.tags is None or not d.words:
            continue
        spans = [
            (e["start"], e["end"], e["label"]) for e in predictions[d.article_id]["entities"] if e["field"] == d.field
        ]
        tags, _ = spans_to_bio(d.text, d.words, spans)
        gold.append(d.tags)
        pred.append(tags)
    return token_diagnostics(gold, pred)


def data_files(ctx: Context) -> tuple[Path, Path]:
    """(articles.jsonl, annotations.jsonl) the run's data came from: the repository snapshot or the bundle."""
    from se363_experiment_a.data import RepoPaths

    if ctx.dataset.source == "bundle":
        base = Path(ctx.dataset.location)
        return base / "articles.jsonl", base / "annotations.jsonl"
    paths = RepoPaths(ctx.root)
    return paths.articles, paths.annotations
