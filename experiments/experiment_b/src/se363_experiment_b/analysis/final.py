"""Final comparison of Experiment B (notebook ``B10_final_comparison``): the 11 Dev configurations, the three
frozen systems on Dev and Test, paired bootstrap on Test, per-type Test metrics and the end-to-end cost.

Reads only: the frozen manifest and model selection report, the scored Test outputs of the frozen systems
(``_final/test/<ID>/metrics``) and the Dev systems of :mod:`systems`. Test metrics are produced by
``se363-exp-b test-score`` (eval-v3, unchanged); nothing here re-scores, re-selects or tunes."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from se363_nlp_core.io import iter_jsonl, sha256_file

from se363_experiment_b.analysis.stats import paired_bootstrap
from se363_experiment_b.analysis.systems import System
from se363_experiment_b.evaluate import headline

TEST_SYSTEMS = ("B00", "B03", "B06")
ROLES = {"B00": "Initial Baseline", "B03": "Prompting tốt nhất (retrieval few-shot)", "B06": "Model được chọn (QLoRA)"}
DEV_ORDER = ("B00", "B01", "B02", "B03", "B04", "B07", "B05", "B05R", "B06", "B08", "B09")
TYPES = ("earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other")
DETECTION = ("detection_tp", "detection_fp", "detection_fn")
TYPED = ("typed_tp", "typed_fp", "typed_fn")


def final_dir(root: Path) -> Path:
    return Path(root) / "experiments/outputs/experiment_b/_final"


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def provenance(root: Path) -> dict[str, Any]:
    """Frozen manifest digest, the selection it records, and for every Test system that its predictions and
    metrics belong to that manifest (else ValueError)."""
    d = final_dir(root)
    frozen_path = d / "frozen_evaluation_manifest.json"
    recorded = (d / "frozen_evaluation_manifest.json.sha256").read_text().split()[0]
    actual = sha256_file(frozen_path)
    if actual != recorded:
        raise ValueError("frozen manifest changed after freezing")
    frozen = _json(frozen_path)
    if sha256_file(d / "model_selection_report.json") != frozen["model_selection"]["report_sha256"]:
        raise ValueError("model selection report changed after freezing")
    out: dict[str, Any] = {
        "frozen_manifest_sha256": actual,
        "frozen_at": frozen["frozen_at"],
        "selected": frozen["model_selection"]["selected"],
        "test_systems": frozen["model_selection"]["test_systems"],
        "evaluation_version": frozen["evaluation"]["version"],
        "source_revision": frozen["code"]["git"]["revision"],
        "source_tree_sha256": frozen["code"]["source_tree_sha256"],
        "systems": {},
    }
    for eid in out["test_systems"]:
        t = d / "test" / eid
        run = _json(t / "metrics/test_prediction_run.json")
        met = _json(t / "metrics/test_metrics.json")
        pred_ok = sha256_file(t / "predictions/test_predictions.jsonl") == run["predictions_sha256"]
        if not (pred_ok and run["frozen_manifest_sha256"] == actual and met["frozen_manifest_sha256"] == actual):
            raise ValueError(f"{eid}: Test outputs do not belong to the frozen manifest")
        out["systems"][eid] = {
            "predicted_at": run["started_at"],
            "scored_at": met["scored_at"],
            "reference_labels_loaded_for_prediction": run["reference_labels_loaded"],
            "data_source": run["data_source"],
            "predictions_sha256": run["predictions_sha256"],
        }
    return out


def load_test(root: Path, ids: Sequence[str] = TEST_SYSTEMS) -> dict[str, dict[str, Any]]:
    d = final_dir(root) / "test"
    return {
        e: {
            "metrics": _json(d / e / "metrics/test_metrics.json"),
            "rows": list(iter_jsonl(d / e / "metrics/test_article_metrics.jsonl")),
            "run": _json(d / e / "metrics/test_prediction_run.json"),
        }
        for e in ids
    }


def metric_row(eid: str, metrics: Mapping[str, Any], split: str) -> dict[str, Any]:
    h = headline(metrics)
    t = metrics["typed_event_micro"]
    lo, hi = h["typed_f1_ci95"]
    det_ci = metrics.get("bootstrap", {}).get("event_detection_micro_f1", {})
    return {
        "experiment_id": eid,
        "split": split,
        "typed_p": h["typed_event_micro_precision"],
        "typed_r": h["typed_event_micro_recall"],
        "typed_f1": h["typed_event_micro_f1"],
        "typed_f1_ci_low": lo,
        "typed_f1_ci_high": hi,
        "typed_macro_f1": h["typed_event_macro_f1"],
        "tp": t["tp"],
        "fp": t["fp"],
        "fn": t["fn"],
        "detection_p": h["event_detection_micro_precision"],
        "detection_r": h["event_detection_micro_recall"],
        "detection_f1": h["event_detection_micro_f1"],
        "detection_f1_ci_low": (det_ci.get("ci95") or [None, None])[0] if isinstance(det_ci, dict) else None,
        "detection_f1_ci_high": (det_ci.get("ci95") or [None, None])[1] if isinstance(det_ci, dict) else None,
        "participants_matched_f1": h["participants_on_detection_matches_f1"],
        "participants_e2e_p": h["participants_end_to_end_precision"],
        "participants_e2e_r": h["participants_end_to_end_recall"],
        "participants_e2e_f1": h["participants_end_to_end_f1"],
        "evidence_token_f1": h["evidence_tokens_on_detection_matches_f1"],
        "exact_grounding_rate": h["exact_verbatim_grounding_rate"],
        "ungrounded_evidence_rate": h["ungrounded_evidence_rate"],
        "matched_type_accuracy": h["matched_event_type_accuracy"],
        "event_count_mae": h["event_count_mae"],
        "zero_event_fp_rate": h["zero_event_false_positive_rate"],
        "article_failure_rate": h["article_any_failure_rate"],
        "recall_2_events": h["recall_articles_with_2_events"],
        "recall_3plus_events": h["recall_articles_with_3plus_events"],
    }


def dev_table(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for e in DEV_ORDER:
        s = systems[e]
        r = metric_row(e, s.metrics, "dev")
        r.update(display=s.display, family=s.family, post_hoc=s.post_hoc, run_id=s.run_id or "Phase 3.18 B0")
        rows.append(r)
    return pd.DataFrame(rows)


def dev_test_table(systems: Mapping[str, System], test: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    rows = [metric_row(e, systems[e].metrics, "dev") for e in TEST_SYSTEMS]
    rows += [metric_row(e, test[e]["metrics"], "test") for e in TEST_SYSTEMS]
    return pd.DataFrame(rows)


def generalization(table: pd.DataFrame, cols: Sequence[str]) -> pd.DataFrame:
    dev = table[table.split == "dev"].set_index("experiment_id")
    tst = table[table.split == "test"].set_index("experiment_id")
    out = []
    for e in TEST_SYSTEMS:
        for c in cols:
            out.append({"experiment_id": e, "metric": c, "dev": dev.at[e, c], "test": tst.at[e, c]})
    df = pd.DataFrame(out)
    df["test_minus_dev"] = (df.test - df.dev).round(4)
    return df


def paired(
    rows: Mapping[str, Sequence[Mapping[str, Any]]],
    pairs: Sequence[tuple[str, str]],
    resamples: int,
    seed: int,
    split: str,
) -> pd.DataFrame:
    out = []
    for a, b in pairs:
        for name, keys in (("typed F1", TYPED), ("detection F1", DETECTION)):
            r = paired_bootstrap(rows[a], rows[b], resamples, seed, keys=keys)
            lo, hi = r["ci95"]
            out.append(
                {
                    "split": split,
                    "comparison": f"{a} − {b}",
                    "metric": name,
                    "difference": r["difference"],
                    "ci_low": lo,
                    "ci_high": hi,
                    "share_le_0": r["share_le_0"],
                    "units": r["units"],
                    "ci_excludes_0": lo > 0 or hi < 0,
                }
            )
    return pd.DataFrame(out)


def per_type(metrics_by_id: Mapping[str, Mapping[str, Any]], split: str) -> pd.DataFrame:
    rows = []
    for e, m in metrics_by_id.items():
        for t in TYPES:
            v = m["typed_per_type"].get(t, {})
            rows.append(
                {
                    "experiment_id": e,
                    "split": split,
                    "event_type": t,
                    "support": v.get("support", 0),
                    "tp": v.get("tp", 0),
                    "fp": v.get("fp", 0),
                    "fn": v.get("fn", 0),
                    "precision": v.get("precision"),
                    "recall": v.get("recall"),
                    "f1": v.get("f1"),
                }
            )
    return pd.DataFrame(rows)


def recall_by(rows: Mapping[str, Sequence[Mapping[str, Any]]], key: str, split: str) -> pd.DataFrame:
    out = []
    for e, rs in rows.items():
        df = pd.DataFrame(rs)
        df = df[df.reference_events > 0]
        for g, sub in df.groupby(key):
            ref = int(sub.reference_events.sum())
            tp = int(sub.typed_tp.sum())
            out.append(
                {
                    "experiment_id": e,
                    "split": split,
                    "grouping": key,
                    "group": g,
                    "articles": len(sub),
                    "reference_events": ref,
                    "typed_tp": tp,
                    "recall": round(tp / ref, 4) if ref else None,
                }
            )
    return pd.DataFrame(out)


def cost_record(root: Path) -> dict[str, Any]:
    return _json(final_dir(root) / "experiment_b_cost.json")


def cost_table(record: Mapping[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(record["phases"])


# ---------------------------------------------------------------------------------------------- figures
# Systems are named on the axis; bars of a system take its family colour (figures.FAMILY_COLORS); Dev vs Test
# and metric slots use fixed colours, every figure is saved as PNG 300 DPI + SVG + the plotted CSV.

SPLIT_COLORS = {"dev": "#8fbcef", "test": "#257de0"}
FAMILY = {"B00": "baseline", "B03": "prompting", "B06": "sft"}


def _labels(ax: Any, xs: Any, values: Any, tops: Any = None, fmt: str = "{:.3f}", size: int = 7) -> None:
    from se363_experiment_a.figures import TEXT

    for k, (x, v) in enumerate(zip(xs, values, strict=True)):
        y = v if tops is None else max(v, tops[k])
        ax.annotate(
            fmt.format(v),
            (x, y),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=size,
            color=TEXT,
        )


def dev_test_bars(table: pd.DataFrame, directory: Path, name: str) -> dict:
    """Typed F1 with CI95 on Dev and Test for the three frozen systems."""
    import matplotlib.pyplot as plt
    import numpy as np
    from se363_experiment_a.figures import TEXT, save, setup

    setup()
    fig, ax = plt.subplots(figsize=(7.5, 4))
    xs = np.arange(len(TEST_SYSTEMS))
    w = 0.36
    for k, split in enumerate(("dev", "test")):
        sub = table[table.split == split].set_index("experiment_id").loc[list(TEST_SYSTEMS)]
        pos = xs + (k - 0.5) * w
        ax.bar(pos, sub.typed_f1, w - 0.04, color=SPLIT_COLORS[split], label=split.capitalize() + " (115 bài)")
        ax.errorbar(
            pos,
            sub.typed_f1,
            yerr=[sub.typed_f1 - sub.typed_f1_ci_low, sub.typed_f1_ci_high - sub.typed_f1],
            fmt="none",
            ecolor=TEXT,
            elinewidth=1,
            capsize=3,
        )
        _labels(ax, pos, sub.typed_f1.to_numpy(), sub.typed_f1_ci_high.to_numpy())
    ax.set_xticks(xs, [f"{e}\n{ROLES[e]}" for e in TEST_SYSTEMS], fontsize=8)
    ax.set_ylabel("typed micro F1 (CI95)")
    ax.set_ylim(0, 0.8)
    ax.set_title("Dev và Test của ba hệ đã freeze")
    ax.legend(loc="upper left")
    cols = ["experiment_id", "split", "typed_f1", "typed_f1_ci_low", "typed_f1_ci_high", "typed_p", "typed_r"]
    return save(fig, directory, name, table[cols])


def prf_bars(table: pd.DataFrame, directory: Path, name: str, title: str, ylabel: str) -> dict:
    """Typed precision / recall / F1 (F1 with CI95) per system, one split."""
    import matplotlib.pyplot as plt
    import numpy as np
    from se363_experiment_a.figures import PAIR, TEXT, save, setup

    setup()
    fig, ax = plt.subplots(figsize=(7.5, 4))
    xs = np.arange(len(table))
    w = 0.26
    for k, (col, key) in enumerate((("typed_p", "precision"), ("typed_r", "recall"), ("typed_f1", "f1"))):
        pos = xs + (k - 1) * w
        ax.bar(pos, table[col], w - 0.03, color=PAIR[key], label=key.capitalize())
        if key == "f1":
            ax.errorbar(
                pos,
                table[col],
                yerr=[table[col] - table.typed_f1_ci_low, table.typed_f1_ci_high - table[col]],
                fmt="none",
                ecolor=TEXT,
                elinewidth=1,
                capsize=3,
            )
            _labels(ax, pos, table[col].to_numpy(), table.typed_f1_ci_high.to_numpy())
        else:
            _labels(ax, pos, table[col].to_numpy(), fmt="{:.2f}", size=6)
    ax.set_xticks(xs, table.experiment_id)
    ax.set_ylim(0, 1)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(loc="upper left", ncol=3)
    return save(
        fig,
        directory,
        name,
        table[
            ["experiment_id", "typed_p", "typed_r", "typed_f1", "typed_f1_ci_low", "typed_f1_ci_high", "tp", "fp", "fn"]
        ],
    )


def metric_panels(table: pd.DataFrame, metrics: Mapping[str, str], directory: Path, name: str, title: str) -> dict:
    """Participant and evidence metrics: one panel per split, metrics on the axis, one bar per system."""
    import matplotlib.pyplot as plt
    import numpy as np
    from se363_experiment_a.figures import save, setup

    from se363_experiment_b.analysis.figures import FAMILY_COLORS

    setup()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    keys = list(metrics)
    xs = np.arange(len(keys))
    w = 0.26
    for ax, split in zip(axes, ("dev", "test"), strict=True):
        sub = table[table.split == split].set_index("experiment_id")
        for k, e in enumerate(TEST_SYSTEMS):
            vals = sub.loc[e, keys].astype(float).to_numpy()
            pos = xs + (k - 1) * w
            bars = ax.bar(pos, vals, w - 0.03, color=FAMILY_COLORS[FAMILY[e]], label=e)
            if e == "B00":
                for b in bars:
                    b.set_hatch("..")
            _labels(ax, pos, vals, fmt="{:.2f}", size=6)
        ax.set_xticks(xs, [metrics[k] for k in keys], fontsize=8)
        ax.set_title(split.capitalize())
        ax.set_ylim(0, 1.1)
    axes[0].set_ylabel("điểm")
    axes[0].legend(loc="upper left", ncol=3)
    fig.suptitle(title)
    return save(fig, directory, name, table[["experiment_id", "split", *keys]])


def delta_bars(paired_df: pd.DataFrame, directory: Path, name: str) -> dict:
    """Typed F1 difference to B00 with paired CI95, Dev and Test."""
    import matplotlib.pyplot as plt
    import numpy as np
    from se363_experiment_a.figures import TEXT, save, setup

    setup()
    sub = paired_df[(paired_df.metric == "typed F1") & paired_df.comparison.str.endswith("− B00")].copy()
    comps = list(dict.fromkeys(sub.comparison))
    fig, ax = plt.subplots(figsize=(7.5, 4))
    xs = np.arange(len(comps))
    w = 0.36
    for k, split in enumerate(("dev", "test")):
        s = sub[sub.split == split].set_index("comparison").loc[comps]
        pos = xs + (k - 0.5) * w
        ax.bar(pos, s.difference, w - 0.04, color=SPLIT_COLORS[split], label=split.capitalize())
        ax.errorbar(
            pos,
            s.difference,
            yerr=[s.difference - s.ci_low, s.ci_high - s.difference],
            fmt="none",
            ecolor=TEXT,
            elinewidth=1,
            capsize=3,
        )
        _labels(ax, pos, s.difference.to_numpy(), s.ci_high.to_numpy(), fmt="{:+.3f}")
    ax.axhline(0, color="#999999", linewidth=1)
    ax.set_xticks(xs, comps)
    ax.set_ylabel("ΔF1 so với B00 (paired bootstrap, CI95)")
    ax.set_title("Mức cải thiện typed F1 so với Initial Baseline")
    ax.set_ylim(min(-0.05, float(sub.ci_low.min()) - 0.02), float(sub.ci_high.max()) + 0.06)
    ax.legend(loc="upper right")
    return save(fig, directory, name, sub)


def cost_bars(costs: pd.DataFrame, directory: Path, name: str) -> dict:
    """Actual Vast.ai cost per phase of Experiment B (horizontal bars, total in the title)."""
    import matplotlib.pyplot as plt
    import numpy as np
    from se363_experiment_a.figures import PALETTE, save, setup

    setup()
    fig, ax = plt.subplots(figsize=(8, 0.55 * len(costs) + 1.4))
    ys = np.arange(len(costs))[::-1]
    ax.barh(ys, costs.usd, 0.6, color=PALETTE[0])
    for y, v in zip(ys, costs.usd, strict=True):
        ax.annotate(f"{v:.3f}", (v, y), xytext=(3, 0), textcoords="offset points", va="center", fontsize=8)
    ax.set_yticks(ys, costs.phase, fontsize=8)
    ax.set_xlabel("USD (hoá đơn / credit Vast.ai thực tế)")
    ax.set_xlim(0, float(costs.usd.max()) * 1.2)
    ax.set_title(f"Tổng chi phí GPU của Experiment B: {costs.usd.sum():.3f} USD")
    return save(fig, directory, name, costs)
