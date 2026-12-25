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


# Finalization policy (2026-12-25): the seed-2 retraining runs are the official runs of these experiments;
# the earlier seed-319 runs stay as historical results (seed comparison). No seed is chosen by its score.
OFFICIAL_SEED = {"A01": 2, "A02": 2, "A03": 2, "A04": 2, "A06": 2}
HISTORICAL_SEED = {"A01": 319, "A02": 319, "A03": 319, "A04": 319, "A06": 319}


def _comparable(runs: Sequence[dict[str, Any]], eid: str, seed: int | None = None) -> list[dict[str, Any]]:
    out = [
        r
        for r in runs
        if r["experiment_id"] == eid and r.get("comparable") and r["status"] in {"completed", "imported"}
    ]
    return [r for r in out if r.get("seed") == seed] if seed is not None else out


def collect(root: Path) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """(status table with one row per experiment, summaries of the selected comparable runs). The official
    run is the latest comparable run with the official seed (``OFFICIAL_SEED``), else the latest one."""
    runs = list_runs(root)
    status_rows, selected = [], []
    for eid, _name, display in EXPERIMENTS:
        mine = [r for r in runs if r["experiment_id"] == eid]
        comparable = _comparable(runs, eid, OFFICIAL_SEED.get(eid))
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


def _summary(run: dict[str, Any]) -> dict[str, Any]:
    return json.loads((Path(run["_dir"]) / "metrics/summary.json").read_text(encoding="utf-8"))


def seed_comparison(root: Path) -> pd.DataFrame:
    """Historical (seed 319) vs official (seed 2) Dev results of the retrained models. Descriptive only:
    two seeds are no variance estimate, and the official run is fixed by policy, not by score."""
    runs = list_runs(root)
    rows = []
    for eid, _name, display in EXPERIMENTS:
        if eid not in OFFICIAL_SEED:
            continue
        old, new = _comparable(runs, eid, HISTORICAL_SEED[eid]), _comparable(runs, eid, OFFICIAL_SEED[eid])
        row: dict[str, Any] = {"experiment_id": eid, "experiment": display}
        for tag, chosen in (("seed319", old[-1] if old else None), ("seed2", new[-1] if new else None)):
            if chosen is None:
                row[f"{tag}_run_id"] = None
                continue
            sm = _summary(chosen)
            tr = sm.get("training") or {}
            row.update(
                {
                    f"{tag}_run_id": sm["run_id"],
                    f"{tag}_strict_micro_f1": sm["dev"]["strict_micro_f1"],
                    f"{tag}_strict_macro_f1": sm["dev"]["strict_macro_f1"],
                    f"{tag}_best_epoch": tr.get("best_epoch"),
                    f"{tag}_epochs_run": tr.get("epochs_run"),
                    f"{tag}_training_seconds": tr.get("training_seconds_measured"),
                }
            )
        if row.get("seed319_strict_micro_f1") is not None and row.get("seed2_strict_micro_f1") is not None:
            a, b = row["seed319_strict_micro_f1"], row["seed2_strict_micro_f1"]
            row["delta_f1_seed2_minus_seed319"] = round(b - a, 4)
            row["mean_f1_two_seeds"] = round((a + b) / 2, 4)
        rows.append(row)
    return pd.DataFrame(rows)


SELECTION_RULE = (
    "Pre-registered on 2026-12-25 before the seed-2 results were seen: the champion is the official run with the "
    "highest Dev strict micro F1 (eval-v3, 115 Dev articles); the runner-up is the second highest. Ties at 4 "
    "decimals go to the higher Dev strict macro F1. Bootstrap CIs are reported; overlapping CIs are stated as "
    "'not separable on Dev'. Test is not used and the choice is not revisited after Test."
)


def model_selection(table: pd.DataFrame) -> dict[str, Any]:
    """Champion and runner-up from the A09 Dev comparison table (official runs only)."""
    ranked = table.sort_values(["strict_micro_f1", "strict_macro_f1"], ascending=False).reset_index(drop=True)
    top, second = ranked.iloc[0], ranked.iloc[1]

    def entry(r: Any) -> dict[str, Any]:
        return {
            "experiment_id": r.experiment_id,
            "experiment": r.experiment,
            "run_id": r.run_id,
            "dev_strict_micro_f1": float(r.strict_micro_f1),
            "dev_strict_micro_f1_ci": [r.strict_micro_f1_ci_low, r.strict_micro_f1_ci_high],
            "dev_strict_macro_f1": float(r.strict_macro_f1),
        }

    lo, hi = top.strict_micro_f1_ci_low, second.strict_micro_f1_ci_high
    separable = bool(pd.notna(lo) and pd.notna(hi) and lo > hi)
    return {
        "decided_on": "dev",
        "test_seen": False,
        "rule": SELECTION_RULE,
        "champion": entry(top),
        "runner_up": entry(second),
        "champion_minus_runner_up_f1": round(float(top.strict_micro_f1 - second.strict_micro_f1), 4),
        "separable_on_dev_by_bootstrap_ci": separable,
        "ranking": [entry(r) for r in ranked.itertuples()],
    }


def official_runs(root: Path, artifact_root: Path) -> dict[str, dict[str, str]]:
    """ID -> {run_dir, artifact_dir} of the official runs (input of ``se363-exp-a freeze``)."""
    from se363_experiment_a.artifacts import TRAINED

    _, selected = collect(root)
    out: dict[str, dict[str, str]] = {}
    for s in selected:
        run_dir = Path(s["_dir"])
        entry = {"run_dir": str(run_dir.relative_to(root))}
        if s["experiment_id"] in TRAINED:
            art = artifact_root / run_dir.parent.name / run_dir.name.removeprefix("run_")
            entry["artifact_dir"] = str(art.relative_to(root))
        out[s["experiment_id"]] = entry
    return out


def test_table(root: Path) -> pd.DataFrame:
    """Final Test metrics (``_final/test/<ID>/metrics/test_summary.json``) next to the Dev result."""
    from se363_experiment_a.final_test import final_dir

    rows = []
    for eid, _name, display in EXPERIMENTS:
        p = final_dir(root) / "test" / eid / "metrics/test_summary.json"
        if not p.exists():
            continue
        t = json.loads(p.read_text())["test"]
        info_p = p.parent / "test_prediction_run.json"
        info = json.loads(info_p.read_text()) if info_p.exists() else {}
        rows.append(
            {
                "experiment_id": eid,
                "experiment": display,
                "test_strict_micro_p": t["strict_micro_precision"],
                "test_strict_micro_r": t["strict_micro_recall"],
                "test_strict_micro_f1": t["strict_micro_f1"],
                "test_strict_micro_f1_ci_low": t.get("strict_micro_f1_ci_low"),
                "test_strict_micro_f1_ci_high": t.get("strict_micro_f1_ci_high"),
                "test_strict_macro_f1": t["strict_macro_f1"],
                "test_overlap_micro_f1": t["overlap_micro_f1"],
                "test_tp": t["tp"],
                "test_fp": t["fp"],
                "test_fn": t["fn"],
                **{f"test_{lab}_f1": t[f"{lab}_f1"] for lab in ENTITY_LABELS},
                "test_device": info.get("device"),
                "test_prediction_seconds": info.get("seconds"),
            }
        )
    return pd.DataFrame(rows)


def _grouped(ax: plt.Axes, names: Sequence[str], series: Sequence[tuple[str, Sequence[float], str]]) -> None:
    k = len(series)
    w = 0.8 / k
    for j, (label, values, color) in enumerate(series):
        xs = [i + (j - (k - 1) / 2) * w for i in range(len(names))]
        bars = ax.bar(xs, values, w * 0.92, color=color, label=label)
        figures._bar_labels(ax, bars, "{:.3f}")
    ax.set_xticks(range(len(names)), names, rotation=20, ha="right")


def final_figures(
    dev: pd.DataFrame, test: pd.DataFrame, seeds: pd.DataFrame, histories: dict[str, pd.DataFrame], directory: Path
) -> dict[str, Any]:
    """Test P/R/F1, Dev vs Test F1, per-label Test F1, seed 319 vs seed 2, Dev F1 curves of the trained models."""
    figures.setup()
    out: dict[str, Any] = {}
    if not test.empty:
        n = len(test)
        fig, ax = plt.subplots(figsize=(max(6, 1.4 * n + 2), 3.8))
        _grouped(
            ax,
            test.experiment.tolist(),
            [
                ("Precision", test.test_strict_micro_p.tolist(), figures.PAIR["precision"]),
                ("Recall", test.test_strict_micro_r.tolist(), figures.PAIR["recall"]),
                ("F1", test.test_strict_micro_f1.tolist(), figures.PAIR["f1"]),
            ],
        )
        ax.set_ylim(0, 1.12)
        ax.set_ylabel("Test strict micro score")
        ax.set_title(f"Precision, recall and F1 on Test (strict micro, {n} models, 115 articles)")
        ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.28))
        out["test_prf"] = figures.save(fig, directory, "test_precision_recall_f1", test)
        both = dev[["experiment_id", "experiment", "strict_micro_f1"]].merge(
            test[["experiment_id", "test_strict_micro_f1"]], on="experiment_id"
        )
        both["gap_test_minus_dev"] = (both.test_strict_micro_f1 - both.strict_micro_f1).round(4)
        fig, ax = plt.subplots(figsize=(max(6, 1.2 * len(both) + 2), 3.8))
        _grouped(
            ax,
            both.experiment.tolist(),
            [
                ("Dev", both.strict_micro_f1.tolist(), figures.PAIR["strict"]),
                ("Test", both.test_strict_micro_f1.tolist(), figures.PAIR["overlap"]),
            ],
        )
        ax.set_ylim(0, 1.12)
        ax.set_ylabel("Strict micro F1")
        ax.set_title("Dev vs Test strict micro F1 (official runs)")
        ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.28))
        out["dev_vs_test"] = figures.save(fig, directory, "dev_vs_test_f1", both)
        long = test.melt(
            id_vars="experiment",
            value_vars=[f"test_{lab}_f1" for lab in ENTITY_LABELS],
            var_name="label",
            value_name="f1",
        )
        long["label"] = long.label.str.replace("test_", "").str.replace("_f1", "")
        fig, ax = plt.subplots(figsize=(max(6, 1.5 * n + 2), 3.8))
        for k, lab in enumerate(ENTITY_LABELS):
            v = long[long.label == lab].f1
            ax.bar([i + (k - 1.5) * 0.2 for i in range(n)], v, 0.18, color=figures.LABEL_COLORS[lab], label=lab)
        ax.set_xticks(range(n), test.experiment, rotation=20, ha="right")
        ax.set_ylim(0, 1.08)
        ax.set_ylabel("Test strict F1")
        ax.set_title("Per-label strict F1 on Test")
        ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.28))
        out["test_per_label"] = figures.save(fig, directory, "test_per_label_f1", long)
    need = {"seed319_strict_micro_f1", "seed2_strict_micro_f1"}
    s = seeds.dropna(subset=sorted(need)) if need <= set(seeds.columns) else pd.DataFrame()
    if not s.empty:
        fig, ax = plt.subplots(figsize=(max(6, 1.2 * len(s) + 2), 3.8))
        _grouped(
            ax,
            s.experiment.tolist(),
            [
                ("Seed 319 (historical)", s.seed319_strict_micro_f1.tolist(), figures.NEUTRAL),
                ("Seed 2 (official)", s.seed2_strict_micro_f1.tolist(), figures.PAIR["f1"]),
            ],
        )
        lo = min(s.seed319_strict_micro_f1.min(), s.seed2_strict_micro_f1.min())
        ax.set_ylim(max(0, lo - 0.1), 1.02)
        ax.set_ylabel("Dev strict micro F1")
        ax.set_title("Previous run (seed 319) vs seed 2 on Dev: two runs, descriptive only")
        ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.28))
        out["seed_comparison"] = figures.save(fig, directory, "seed_comparison_f1", s)
    if histories:
        rows = []
        fig, axes = plt.subplots(1, 2, figsize=(11, 4))
        for name, h in histories.items():
            h = h.dropna(subset=["val_strict_micro_f1"]) if "val_strict_micro_f1" in h else h
            axes[0].plot(h.epoch, h.train_loss, marker="o", markersize=3, linewidth=2, label=name)
            if "val_strict_micro_f1" in h:
                axes[1].plot(h.epoch, h.val_strict_micro_f1, marker="o", markersize=3, linewidth=2, label=name)
            rows += [
                {"experiment": name, **r} for r in h[["epoch", "train_loss", "val_strict_micro_f1"]].to_dict("records")
            ]
        axes[0].set_title("Training loss per epoch (seed 2)")
        axes[0].set_xlabel("Epoch")
        axes[0].set_ylabel("Train loss")
        axes[0].set_yscale("log")
        axes[1].set_title("Dev strict micro F1 per epoch (seed 2)")
        axes[1].set_xlabel("Epoch")
        axes[1].set_ylabel("Dev strict micro F1")
        axes[1].legend(fontsize=8)
        out["training_curves"] = figures.save(fig, directory, "training_loss_dev_f1_curves", pd.DataFrame(rows))
    return out
