"""Report-ready figures: PNG at 300 DPI + SVG, and the plotted data as CSV next to each figure.

Colours follow the entity, never its rank: entity labels and the strict/overlap pair use fixed slots of one
validated categorical palette; experiments are told apart by axis labels, not colour. Every figure has a
title, axis labels and its support (counts) in the title or labels. No figure is drawn without data."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402
from se363_nlp_core.contracts import ENTITY_LABELS  # noqa: E402

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
LABEL_COLORS = dict(zip(ENTITY_LABELS, PALETTE[:4], strict=True))
PAIR = {
    "strict": PALETTE[0],
    "overlap": PALETTE[1],
    "train": PALETTE[0],
    "validation": PALETTE[1],
    "precision": PALETTE[0],
    "recall": PALETTE[1],
    "f1": PALETTE[2],
    "gold": PALETTE[6],
    "predicted": PALETTE[2],
}
NEUTRAL = "#257de0"
TEXT, GRID = "#191919", "#e5e5e5"
DPI = 300


def setup() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "savefig.dpi": DPI,
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "axes.edgecolor": "#999999",
            "axes.labelcolor": TEXT,
            "text.color": TEXT,
            "xtick.color": TEXT,
            "ytick.color": TEXT,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "axes.axisbelow": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "lines.linewidth": 2,
            "svg.hashsalt": "se363-experiment-a",
            "font.family": "DejaVu Sans",
        }
    )


def save(fig: plt.Figure, directory: Path, name: str, data: pd.DataFrame) -> dict[str, str]:
    """``<name>.png`` (300 DPI), ``<name>.svg`` and ``<name>.csv`` (the plotted values)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    paths = {}
    for ext in ("png", "svg"):
        p = directory / f"{name}.{ext}"
        fig.savefig(p, dpi=DPI, bbox_inches="tight", metadata={"Software": None} if ext == "png" else {"Date": None})
        paths[ext] = str(p)
    p = directory / f"{name}.csv"
    data.to_csv(p, index=False)
    paths["csv"] = str(p)
    plt.close(fig)
    return paths


def _bar_labels(ax: plt.Axes, bars: Any, fmt: str = "{:.3f}", tops: Any = None) -> None:
    """Value above each bar; ``tops`` (e.g. CI upper ends) lifts a label clear of an error bar."""
    for k, b in enumerate(bars):
        h = b.get_height()
        y = max(h, tops[k]) if tops is not None and tops[k] == tops[k] else h
        ax.annotate(
            fmt.format(h),
            (b.get_x() + b.get_width() / 2, y),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=7,
            color=TEXT,
        )


# ------------------------------------------------------------------------------- per-run figures


def per_label_prf(metrics: Mapping[str, Any], title: str, directory: Path) -> dict[str, str]:
    per = metrics["strict_per_label"]
    rows = [
        {"label": lab, "metric": m, "value": per[lab][m], "support": per[lab]["tp"] + per[lab]["fn"]}
        for lab in ENTITY_LABELS
        for m in ("precision", "recall", "f1")
    ]
    df = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    width = 0.26
    for k, m in enumerate(("precision", "recall", "f1")):
        sub = df[df.metric == m]
        bars = ax.bar(
            [i + (k - 1) * width for i in range(len(ENTITY_LABELS))],
            sub.value,
            width - 0.02,
            color=PAIR[m],
            label=m.capitalize(),
        )
        _bar_labels(ax, bars, "{:.2f}")
    support = {lab: per[lab]["tp"] + per[lab]["fn"] for lab in ENTITY_LABELS}
    ax.set_xticks(range(len(ENTITY_LABELS)), [f"{lab}\n(gold n={support[lab]})" for lab in ENTITY_LABELS])
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Strict entity-level score")
    ax.set_title(title)
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    return save(fig, directory, "per_label_prf", df)


def strict_vs_overlap(metrics: Mapping[str, Any], title: str, directory: Path) -> dict[str, str]:
    rows = [
        {"aggregate": "micro", "matching": "strict", "f1": metrics["strict_micro"]["f1"]},
        {"aggregate": "micro", "matching": "overlap", "f1": metrics["overlap_micro"]["f1"]},
        {"aggregate": "macro", "matching": "strict", "f1": metrics["strict_macro_f1"]},
        {"aggregate": "macro", "matching": "overlap", "f1": metrics["overlap_macro_f1"]},
    ]
    for lab in ENTITY_LABELS:
        rows.append({"aggregate": lab, "matching": "strict", "f1": metrics["strict_per_label"][lab]["f1"]})
        rows.append({"aggregate": lab, "matching": "overlap", "f1": metrics["overlap_per_label"][lab]["f1"]})
    df = pd.DataFrame(rows)
    groups = list(dict.fromkeys(df["aggregate"]))
    fig, ax = plt.subplots(figsize=(8, 3.8))
    for k, m in enumerate(("strict", "overlap")):
        sub = df[df.matching == m]
        bars = ax.bar(
            [i + (k - 0.5) * 0.38 for i in range(len(groups))],
            sub.f1,
            0.36,
            color=PAIR[m],
            label=f"{m.capitalize()} match",
        )
        _bar_labels(ax, bars, "{:.2f}")
    ax.set_xticks(range(len(groups)), [g if g in ENTITY_LABELS else f"{g} avg" for g in groups])
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("F1")
    ax.set_title(title)
    ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    return save(fig, directory, "strict_vs_overlap_f1", df)


def prediction_distribution(
    predictions: Mapping[str, Mapping[str, Any]],
    references: Mapping[str, Any],
    ids: Sequence[str],
    title: str,
    directory: Path,
) -> dict[str, str]:
    rows = []
    for lab in ENTITY_LABELS:
        g = sum(1 for a in ids for m in references[a].entities if m.label == lab)
        p = sum(1 for a in ids for e in predictions.get(a, {}).get("entities", []) if e["label"] == lab)
        rows += [{"label": lab, "source": "gold", "mentions": g}, {"label": lab, "source": "predicted", "mentions": p}]
    df = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for k, src in enumerate(("gold", "predicted")):
        sub = df[df.source == src]
        bars = ax.bar(
            [i + (k - 0.5) * 0.38 for i in range(4)],
            sub.mentions,
            0.36,
            color=PAIR[src],
            label=f"{src.capitalize()} mentions",
        )
        _bar_labels(ax, bars, "{:.0f}")
    ax.set_xticks(range(4), ENTITY_LABELS)
    ax.set_ylabel(f"Mentions ({len(ids)} articles)")
    ax.set_title(title)
    ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    return save(fig, directory, "entity_prediction_distribution", df)


def latency_distribution(seconds: Sequence[float], unit: str, title: str, directory: Path) -> dict[str, str] | None:
    """Histogram of measured per-unit latencies; nothing is drawn without measurements."""
    vals = [float(s) for s in seconds if s is not None]
    if not vals:
        return None
    df = pd.DataFrame({unit: range(len(vals)), "seconds": vals})
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ax.hist(vals, bins=min(30, max(5, len(vals) // 4)), color=NEUTRAL, edgecolor="white", linewidth=1)
    s = sorted(vals)
    p50, p95 = s[len(s) // 2], s[min(len(s) - 1, int(0.95 * len(s)))]
    for v, name in ((p50, "p50"), (p95, "p95")):
        ax.axvline(v, color=TEXT, linewidth=1, linestyle="--")
        ax.annotate(
            f"{name} {v:.2f}s", (v, ax.get_ylim()[1] * 0.92), xytext=(3, 0), textcoords="offset points", fontsize=8
        )
    ax.set_xlabel(f"Seconds per {unit}")
    ax.set_ylabel(f"{unit.capitalize()}s (n={len(vals)})")
    ax.set_title(title)
    return save(fig, directory, "inference_latency_distribution", df)


def training_curves(
    history: Sequence[Mapping[str, Any]], steps: Sequence[Mapping[str, Any]], title: str, directory: Path
) -> dict[str, dict[str, str]]:
    """Loss (train vs validation), validation strict F1 per epoch, learning rate per optimiser step."""
    out: dict[str, dict[str, str]] = {}
    if not history:
        return out
    h = pd.DataFrame(history)
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.plot(h.epoch, h.train_loss, marker="o", markersize=5, color=PAIR["train"], label="Train loss (epoch mean)")
    ax.plot(h.epoch, h.val_loss, marker="s", markersize=5, color=PAIR["validation"], label="Dev loss")
    ax.set_xlabel("Epoch")
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylabel("Loss (per word / token)")
    ax.set_title(f"{title}: training and Dev loss")
    ax.legend()
    out["loss"] = save(fig, directory, "loss_curves", h[["epoch", "global_step", "train_loss", "val_loss"]])
    if h.val_strict_micro_f1.notna().any():
        fig, ax = plt.subplots(figsize=(6.5, 3.6))
        ax.plot(h.epoch, h.val_strict_micro_f1, marker="o", markersize=5, color=PAIR["strict"], label="Strict micro F1")
        ax.plot(
            h.epoch, h.val_overlap_micro_f1, marker="s", markersize=5, color=PAIR["overlap"], label="Overlap micro F1"
        )
        best = h.loc[h.val_strict_micro_f1.idxmax()]
        ax.annotate(
            f"best epoch {int(best.epoch)}: {best.val_strict_micro_f1:.3f}",
            (best.epoch, best.val_strict_micro_f1),
            xytext=(6, -14),
            textcoords="offset points",
            fontsize=8,
        )
        ax.set_xlabel("Epoch")
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_ylabel("Dev F1 (eval-v3)")
        ax.set_ylim(0, 1)
        ax.set_title(f"{title}: Dev F1 per epoch")
        ax.legend()
        out["val_f1"] = save(
            fig,
            directory,
            "validation_f1_curve",
            h[
                [
                    "epoch",
                    "val_strict_micro_precision",
                    "val_strict_micro_recall",
                    "val_strict_micro_f1",
                    "val_overlap_micro_f1",
                ]
            ],
        )
    if steps:
        s = pd.DataFrame(steps)
        lrs = pd.DataFrame(s["lr"].tolist(), columns=[f"lr_group_{i}" for i in range(len(s["lr"].iloc[0]))])
        s = pd.concat([s[["epoch", "global_step", "train_loss"]], lrs], axis=1)
        fig, ax = plt.subplots(figsize=(6.5, 3.4))
        for i, col in enumerate(lrs.columns):
            ax.plot(s.global_step, s[col], color=PALETTE[i % len(PALETTE)], label=col.replace("_", " "))
        ax.set_xlabel("Optimiser step")
        ax.set_ylabel("Learning rate")
        ax.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
        ax.set_title(f"{title}: learning-rate schedule")
        if len(lrs.columns) > 1:
            ax.legend()
        out["lr"] = save(fig, directory, "learning_rate_curve", s)
    return out
