"""Report / slide figures of the Experiment B error analysis: PNG 300 DPI + SVG + the plotted data as CSV
(Experiment A's :func:`se363_experiment_a.figures.save` and style, reused unchanged).

Colour rules (same palette as Experiment A): systems are named on the axis, never told apart by colour alone;
bars of a system take the colour of its *family* (baseline / prompting / SFT / post-hoc repair, the repair also
hatched); metric pairs keep Experiment A's fixed slots (precision / recall / F1, train / validation); many
systems x many groups are drawn as annotated heatmaps (one sequential hue) instead of 9 coloured lines."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from se363_experiment_a.figures import PAIR, PALETTE, TEXT, save, setup  # noqa: E402

FAMILY_COLORS = {
    "baseline": "#8a8a8a",
    "prompting": PALETTE[0],
    "sft": PALETTE[1],
    "repair": PALETTE[3],
    "posthoc": PALETTE[2],
    "extension": PALETTE[4],
}
FAMILY_LABELS = {
    "baseline": "Baseline (B00)",
    "prompting": "Prompting",
    "sft": "SFT",
    "repair": "Post-hoc repair",
    "posthoc": "Post-hoc (B06-based)",
    "extension": "Extension (exploratory)",
}
TYPE_COLORS = dict(
    zip(
        ("earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other"),
        PALETTE[:6],
        strict=True,
    )
)
SEQ = LinearSegmentedColormap.from_list("se363_seq", ["#f4f8fd", "#8fbcef", PALETTE[0], "#0f3f7a"])
DIV = LinearSegmentedColormap.from_list("se363_div", [PALETTE[7], "#f2f2f2", PALETTE[0]])


def _family_legend(ax: plt.Axes, families: Sequence[str]) -> None:
    from matplotlib.patches import Patch

    seen = [f for f in FAMILY_COLORS if f in set(families)]
    ax.legend(
        handles=[
            Patch(
                facecolor=FAMILY_COLORS[f],
                hatch="//" if f == "repair" else None,
                edgecolor="white",
                label=FAMILY_LABELS[f],
            )
            for f in seen
        ],
        loc="upper left",
        fontsize=8,
    )


def _label(ax: plt.Axes, x: float, y: float, text: str, size: int = 7) -> None:
    ax.annotate(
        text, (x, y), xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=size, color=TEXT
    )


def grouped_prf(
    table: pd.DataFrame,
    directory: Path,
    name: str,
    title: str,
    cols: Sequence[str] = ("typed_p", "typed_r", "typed_f1"),
    ci: tuple[str, str] | None = ("typed_f1_ci_low", "typed_f1_ci_high"),
) -> dict:
    setup()
    names = list(table.experiment_id)
    fig, ax = plt.subplots(figsize=(11, 4.4))
    width = 0.27
    keys = ("precision", "recall", "f1")
    for k, col in enumerate(cols):
        xs = np.arange(len(names)) + (k - 1) * width
        bars = ax.bar(xs, table[col], width - 0.03, color=PAIR[keys[k]], label=keys[k].capitalize())
        if keys[k] == "f1" and ci:
            lo, hi = table[ci[0]].to_numpy(), table[ci[1]].to_numpy()
            ax.errorbar(
                xs,
                table[col],
                yerr=[table[col] - lo, hi - table[col]],
                fmt="none",
                ecolor=TEXT,
                elinewidth=1,
                capsize=2,
            )
            for x, v, h in zip(xs, table[col], hi, strict=True):
                _label(ax, x, h, f"{v:.3f}")
        else:
            for b in bars:
                _label(ax, b.get_x() + b.get_width() / 2, b.get_height(), f"{b.get_height():.2f}", 6)
    ax.set_xticks(range(len(names)), names)
    ax.set_ylabel("score (Dev, 115 articles, 159 reference events)")
    ax.set_ylim(0, 1)
    ax.set_title(title)
    ax.legend(loc="upper left", ncol=3)
    return save(fig, directory, name, table[["experiment_id", *cols, *(ci or ())]])


def family_bars(
    table: pd.DataFrame,
    value: str,
    directory: Path,
    name: str,
    title: str,
    ylabel: str,
    lo: str | None = None,
    hi: str | None = None,
    fmt: str = "{:.3f}",
    zero_line: bool = False,
) -> dict:
    setup()
    fig, ax = plt.subplots(figsize=(10, 4))
    xs = np.arange(len(table))
    bars = ax.bar(xs, table[value], 0.62, color=[FAMILY_COLORS[f] for f in table.family], edgecolor="white", hatch=None)
    for b, f in zip(bars, table.family, strict=True):
        if f == "repair":
            b.set_hatch("//")
    if lo and hi:
        ax.errorbar(
            xs,
            table[value],
            yerr=[table[value] - table[lo], table[hi] - table[value]],
            fmt="none",
            ecolor=TEXT,
            elinewidth=1,
            capsize=3,
        )
    lows = table[lo] if lo and hi else table[value]
    for x, v, top, bottom in zip(xs, table[value], table[hi] if hi else table[value], lows, strict=True):
        if v >= 0:
            _label(ax, x, max(v, top), fmt.format(v))
        else:  # below the lower whisker, so the label never sits on the error bar
            ax.annotate(
                fmt.format(v),
                (x, min(v, bottom)),
                xytext=(0, -3),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=7,
                color=TEXT,
            )
    if lo and hi:
        ax.set_ylim(min(0, float(lows.min())) * 1.15 - 0.02, max(0, float(table[hi].max())) * 1.12 + 0.02)
    if zero_line:
        ax.axhline(0, color="#999999", linewidth=1)
    ax.set_xticks(xs, table.experiment_id)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    _family_legend(ax, table.family)
    cols = ["experiment_id", "family", value, *([lo, hi] if lo and hi else [])]
    return save(fig, directory, name, table[cols])


def heatmap(
    matrix: pd.DataFrame,
    directory: Path,
    name: str,
    title: str,
    xlabel: str,
    ylabel: str,
    annot: pd.DataFrame | None = None,
    vmin: float = 0.0,
    vmax: float = 1.0,
    cmap: Any = None,
    fmt: str = "{:.2f}",
    figsize: tuple[float, float] = (8, 4.8),
    data: pd.DataFrame | None = None,
) -> dict:
    setup()
    fig, ax = plt.subplots(figsize=figsize)
    values = matrix.to_numpy(dtype=float)
    im = ax.imshow(np.ma.masked_invalid(values), cmap=cmap or SEQ, vmin=vmin, vmax=vmax, aspect="auto")
    ax.set_xticks(range(matrix.shape[1]), matrix.columns, rotation=30, ha="right")
    ax.set_yticks(range(matrix.shape[0]), matrix.index)
    ax.grid(False)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            v = values[i, j]
            text = "–" if np.isnan(v) else (annot.iloc[i, j] if annot is not None else fmt.format(v))
            dark = not np.isnan(v) and (v - vmin) / ((vmax - vmin) or 1) > 0.6
            ax.text(j, i, text, ha="center", va="center", fontsize=7, color="white" if dark else TEXT)
    fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    out = data if data is not None else matrix.reset_index()
    return save(fig, directory, name, out)


def stacked(
    table: pd.DataFrame,
    parts: Sequence[str],
    colors: Sequence[str],
    directory: Path,
    name: str,
    title: str,
    ylabel: str,
    xcol: str = "experiment_id",
    horizontal: bool = False,
    figsize: tuple = (10, 4.2),
) -> dict:
    setup()
    fig, ax = plt.subplots(figsize=figsize)
    base = np.zeros(len(table))
    xs = np.arange(len(table))
    for part, c in zip(parts, colors, strict=True):
        vals = table[part].to_numpy(dtype=float)
        if horizontal:
            ax.barh(xs, vals, 0.62, left=base, color=c, label=part, edgecolor="white", linewidth=1)
        else:
            ax.bar(xs, vals, 0.62, bottom=base, color=c, label=part, edgecolor="white", linewidth=1)
        for x, b, v in zip(xs, base, vals, strict=True):
            if v >= max(3, 0.06 * (table[list(parts)].sum(axis=1).max())):
                (
                    ax.text(b + v / 2, x, f"{int(v)}", ha="center", va="center", fontsize=7, color="white")
                    if horizontal
                    else ax.text(x, b + v / 2, f"{int(v)}", ha="center", va="center", fontsize=7, color="white")
                )
        base += vals
    if horizontal:
        ax.set_yticks(xs, table[xcol])
        ax.set_xlabel(ylabel)
        ax.invert_yaxis()
    else:
        ax.set_xticks(xs, table[xcol])
        ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.25 if horizontal else -0.08),
        fontsize=8,
        ncol=min(4, len(parts)),
        frameon=False,
    )
    return save(fig, directory, name, table[[xcol, *parts]])


def training_curves(hist: dict[str, pd.DataFrame], directory: Path, name: str, title: str) -> dict:
    setup()
    fig, axes = plt.subplots(1, len(hist), figsize=(4.2 * len(hist), 3.6), squeeze=False)
    rows = []
    for ax, (eid, h) in zip(axes[0], hist.items(), strict=True):
        inner = h[h.phase == "inner"]
        ax.plot(inner.epoch, inner.train_loss, marker="o", markersize=4, color=PAIR["train"], label="train loss")
        ax.plot(inner.epoch, inner.val_loss, marker="o", markersize=4, color=PAIR["validation"], label="inner-val loss")
        best = inner.loc[inner.val_loss.idxmin()]
        ax.axvline(best.epoch, color="#999999", linestyle="--", linewidth=1)
        ax.annotate(
            f"best epoch {int(best.epoch)}\nval {best.val_loss:.3f}",
            (best.epoch, best.val_loss),
            xytext=(6, 12),
            textcoords="offset points",
            fontsize=7,
            color=TEXT,
        )
        ax.set_title(eid)
        ax.set_xlabel("epoch (inner-train)")
        ax.set_ylabel("token cross-entropy")
        ax.set_yscale("log")
        ax.legend(fontsize=7)
        rows += [
            {"experiment_id": eid, **r} for r in h[["phase", "epoch", "train_loss", "val_loss"]].to_dict("records")
        ]
    fig.suptitle(title)
    return save(fig, directory, name, pd.DataFrame(rows))


def scatter_cost(
    table: pd.DataFrame, x: str, y: str, directory: Path, name: str, title: str, xlabel: str, ylabel: str
) -> dict:
    setup()
    fig, ax = plt.subplots(figsize=(7, 4.4))
    for _, r in table.iterrows():
        ax.scatter(
            r[x],
            r[y],
            s=60,
            color=FAMILY_COLORS[r.family],
            edgecolor="white",
            linewidth=1.5,
            hatch="//" if r.family == "repair" else None,
            zorder=3,
        )
        # a neighbour just above (close on the log x-axis) takes the upper slot: this label goes below
        crowded = any(
            o.experiment_id != r.experiment_id
            and abs(np.log10(o[x]) - np.log10(r[x])) < 0.12
            and 0 < o[y] - r[y] < 0.04
            for _, o in table.iterrows()
        )
        ax.annotate(
            r.experiment_id,
            (r[x], r[y]),
            xytext=(5, -10) if crowded else (5, 4),
            textcoords="offset points",
            fontsize=8,
        )
    ax.set_xscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    _family_legend(ax, table.family)
    return save(fig, directory, name, table[["experiment_id", "family", x, y]])


def write_index(entries: Sequence[dict[str, str]], path: Path) -> None:
    pd.DataFrame(entries).to_csv(path, index=False)
