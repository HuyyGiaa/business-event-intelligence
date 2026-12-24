"""A09: collect the standard outputs of Experiment A runs and compare them. Nothing is trained or inferred.

For each experiment the latest *comparable* run (kind ``full`` completed, or ``import``) is used; smoke runs
are listed as status only and never enter a comparison table. Missing values stay empty (NaN) with a reason;
no number is filled in."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
from se363_nlp_core.contracts import ENTITY_LABELS

from se363_experiment_a import figures
from se363_experiment_a.runs import list_runs

EXPERIMENTS = [
    ("A00", "qwen3_zero_shot", "Qwen3-4B zero-shot"),
    ("A01", "bilstm_crf", "BiLSTM-CRF"),
    ("A02", "phobert_softmax", "PhoBERT-softmax"),
    ("A03", "phobert_crf", "PhoBERT-CRF"),
    ("A04", "xlmr_softmax", "XLM-R-softmax"),
    ("A05", "gliner_zero_shot", "GLiNER zero-shot"),
    ("A06", "gliner_finetuned", "GLiNER fine-tuned"),
    ("A07", "qwen3_few_shot", "Qwen3-4B few-shot"),
    ("A08", "qwen3_lora", "Qwen3-4B QLoRA"),
]


def collect(root: Path) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """(status table with one row per experiment, summaries of the selected comparable runs)."""
    runs = list_runs(root)
    status_rows, selected = [], []
    for eid, _name, display in EXPERIMENTS:
        mine = [r for r in runs if r["experiment_id"] == eid]
        comparable = [r for r in mine if r.get("comparable") and r["status"] in {"completed", "imported"}]
        smoke = [r for r in mine if r["kind"] == "smoke"]
        chosen = comparable[-1] if comparable else None
        summary = None
        if chosen:
            p = Path(chosen["_dir"]) / "metrics/summary.json"
            summary = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        if chosen and summary:
            state = "imported (existing results)" if chosen["kind"] == "import" else "training/evaluation completed"
        elif any(r["status"] == "smoke_completed" for r in smoke):
            state = "implementation ready, smoke-tested (no result)"
        elif mine:
            state = f"incomplete ({', '.join(sorted({r['status'] for r in mine}))})"
        else:
            state = "not run"
        status_rows.append(
            {
                "experiment_id": eid,
                "experiment": display,
                "state": state,
                "selected_run": chosen["run_id"] if chosen and summary else None,
                "runs_total": len(mine),
                "smoke_runs": len(smoke),
            }
        )
        if chosen and summary:
            selected.append({"display": display, **summary, "_dir": chosen["_dir"]})
    return pd.DataFrame(status_rows), selected


def comparison_table(selected: Sequence[dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for s in selected:
        dev, lat, model, tr = s["dev"], s.get("latency") or {}, s.get("model") or {}, s.get("training") or {}
        rows.append(
            {
                "experiment_id": s["experiment_id"],
                "experiment": s["display"],
                "approach": s["approach"],
                "strict_micro_p": dev["strict_micro_precision"],
                "strict_micro_r": dev["strict_micro_recall"],
                "strict_micro_f1": dev["strict_micro_f1"],
                "strict_micro_f1_ci_low": dev.get("strict_micro_f1_ci_low"),
                "strict_micro_f1_ci_high": dev.get("strict_micro_f1_ci_high"),
                "strict_macro_p": dev.get("strict_macro_precision"),
                "strict_macro_r": dev.get("strict_macro_recall"),
                "strict_macro_f1": dev["strict_macro_f1"],
                "overlap_micro_f1": dev["overlap_micro_f1"],
                "overlap_macro_f1": dev["overlap_macro_f1"],
                **{f"{lab}_f1": dev[f"{lab}_f1"] for lab in ENTITY_LABELS},
                "total_parameters": model.get("total_parameters"),
                "trainable_parameters": model.get("trainable_parameters"),
                "training_seconds": tr.get("training_seconds_measured"),
                "training_cost_usd": tr.get("training_cost_usd"),
                "latency_p50_s": lat.get("p50_s"),
                "latency_mean_s": lat.get("mean_s"),
                "latency_definition": lat.get("definition", "per-article wall time, one article at a time"),
                "articles_per_second": lat.get("throughput_per_s"),
                "cost_per_1000_articles_usd": (s.get("cost") or {}).get("per_1000_articles_usd"),
                "run_id": s["run_id"],
                "kind": s["kind"],
            }
        )
    return pd.DataFrame(rows)


def _bar(ax: plt.Axes, names: Sequence[str], values: Sequence[float], fmt: str = "{:.3f}", tops: Any = None) -> None:
    width = 0.6 if len(names) > 2 else 0.35
    bars = ax.bar(range(len(names)), values, width, color=figures.NEUTRAL)
    figures._bar_labels(ax, bars, fmt, tops)
    ax.set_xticks(range(len(names)), names, rotation=20, ha="right")
    if len(names) <= 2:
        ax.set_xlim(-0.8, len(names) - 0.2)


def comparison_figures(table: pd.DataFrame, directory: Path) -> dict[str, Any]:
    """Every figure is drawn only from rows that have the value; the CSV lists exactly what was plotted."""
    figures.setup()
    out: dict[str, Any] = {}
    if table.empty:
        return {"note": "no comparable run yet"}
    n = len(table)

    def single(metric: str, title: str, ylabel: str, name: str, fmt: str = "{:.3f}", ylim: float | None = 1.0) -> None:
        sub = table[["experiment", metric]].dropna()
        if sub.empty:
            out[name] = f"N/A: no run reports {metric}"
            return
        fig, ax = plt.subplots(figsize=(max(5, 1.1 * len(sub) + 2), 3.8))
        _bar(ax, sub.experiment.tolist(), sub[metric].tolist(), fmt)
        if ylim:
            ax.set_ylim(0, ylim * 1.08)
        ax.set_ylabel(ylabel)
        ax.set_title(f"{title} ({len(sub)} of {len(EXPERIMENTS)} with results)")
        out[name] = figures.save(fig, directory, name, sub)

    sub = table[["experiment", "strict_micro_f1", "strict_micro_f1_ci_low", "strict_micro_f1_ci_high"]]
    fig, ax = plt.subplots(figsize=(max(5, 1.1 * n + 2), 3.8))
    _bar(ax, sub.experiment.tolist(), sub.strict_micro_f1.tolist(), tops=sub.strict_micro_f1_ci_high.tolist())
    ci = sub.dropna()
    if not ci.empty:
        idx = [sub.experiment.tolist().index(e) for e in ci.experiment]
        ax.errorbar(
            idx,
            ci.strict_micro_f1,
            yerr=[ci.strict_micro_f1 - ci.strict_micro_f1_ci_low, ci.strict_micro_f1_ci_high - ci.strict_micro_f1],
            fmt="none",
            ecolor=figures.TEXT,
            capsize=4,
            linewidth=1,
        )
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Dev strict micro F1 (95% bootstrap CI)")
    ax.set_title(f"Strict entity-level micro F1 on Dev ({n} of {len(EXPERIMENTS)} experiments with results)")
    out["strict_micro_f1"] = figures.save(fig, directory, "strict_micro_f1_comparison", sub)

    single("strict_macro_f1", "Strict macro F1 on Dev", "Dev strict macro F1", "strict_macro_f1_comparison")

    long = table.melt(
        id_vars="experiment",
        value_vars=["strict_micro_p", "strict_micro_r", "strict_micro_f1"],
        var_name="metric",
        value_name="value",
    )
    fig, ax = plt.subplots(figsize=(max(6, 1.4 * n + 2), 3.8))
    for k, (m, lab) in enumerate(
        (("strict_micro_p", "precision"), ("strict_micro_r", "recall"), ("strict_micro_f1", "f1"))
    ):
        v = table[m]
        ax.bar([i + (k - 1) * 0.26 for i in range(n)], v, 0.24, color=figures.PAIR[lab], label=lab.capitalize())
    ax.set_xticks(range(n), table.experiment, rotation=20, ha="right")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Dev strict micro score")
    ax.set_title("Precision, recall and F1 (strict micro, Dev)")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.28))
    out["prf"] = figures.save(fig, directory, "precision_recall_f1_comparison", long)

    long = table.melt(
        id_vars="experiment", value_vars=[f"{lab}_f1" for lab in ENTITY_LABELS], var_name="label", value_name="f1"
    )
    long["label"] = long.label.str.replace("_f1", "")
    fig, ax = plt.subplots(figsize=(max(6, 1.5 * n + 2), 3.8))
    for k, lab in enumerate(ENTITY_LABELS):
        v = long[long.label == lab].f1
        ax.bar([i + (k - 1.5) * 0.2 for i in range(n)], v, 0.18, color=figures.LABEL_COLORS[lab], label=lab)
    ax.set_xticks(range(n), table.experiment, rotation=20, ha="right")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Dev strict F1")
    ax.set_title("Per-label strict F1 on Dev")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.28))
    out["per_label"] = figures.save(fig, directory, "per_label_f1_comparison", long)

    long = table.melt(
        id_vars="experiment", value_vars=["strict_micro_f1", "overlap_micro_f1"], var_name="matching", value_name="f1"
    )
    fig, ax = plt.subplots(figsize=(max(6, 1.2 * n + 2), 3.8))
    for k, (m, key) in enumerate((("strict_micro_f1", "strict"), ("overlap_micro_f1", "overlap"))):
        ax.bar(
            [i + (k - 0.5) * 0.38 for i in range(n)],
            table[m],
            0.36,
            color=figures.PAIR[key],
            label=f"{key.capitalize()} match",
        )
    ax.set_xticks(range(n), table.experiment, rotation=20, ha="right")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Dev micro F1")
    ax.set_title("Strict vs overlap micro F1 on Dev")
    ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.28))
    out["strict_vs_overlap"] = figures.save(fig, directory, "strict_vs_overlap_comparison", long)

    single(
        "training_seconds", "Measured training time", "Training time (s)", "training_time_comparison", "{:.0f}", None
    )
    single("total_parameters", "Total parameters", "Parameters", "parameter_count_comparison", "{:.2e}", None)
    single(
        "latency_p50_s",
        "Median Dev latency per article",
        "Seconds (p50; see definition in CSV)",
        "inference_latency_comparison",
        "{:.2f}",
        None,
    )

    for x, name, label in (
        ("latency_p50_s", "quality_latency_tradeoff", "Median latency per article (s)"),
        ("cost_per_1000_articles_usd", "quality_cost_tradeoff", "Cost per 1,000 articles (USD)"),
    ):
        sub = table[["experiment", x, "strict_micro_f1", "latency_definition"]].dropna(subset=[x])
        if len(sub) < 1:
            out[name] = f"N/A: no run reports {x}"
            continue
        fig, ax = plt.subplots(figsize=(6.5, 4))
        ax.scatter(sub[x], sub.strict_micro_f1, s=60, color=figures.NEUTRAL, edgecolor="white", linewidth=2, zorder=3)
        for _, r in sub.iterrows():
            ax.annotate(r.experiment, (r[x], r.strict_micro_f1), xytext=(6, 4), textcoords="offset points", fontsize=8)
        ax.set_xlabel(label)
        ax.set_ylabel("Dev strict micro F1")
        ax.set_ylim(0, 1)
        ax.set_xlim(0, float(sub[x].max()) * 1.25)
        what = "latency" if "latency" in x else "cost"
        ax.set_title(f"Quality vs {what} ({len(sub)} of {len(EXPERIMENTS)} experiments with results)")
        out[name] = figures.save(fig, directory, name, sub)
    return out
