"""Comparison of the post-hoc runs B08 and B09 with B06 (refit) on Dev, built on the event tables of
:mod:`events` (the evaluator's own matching) and the paired bootstrap of :mod:`stats`.

* :func:`transitions`: per reference event, B06 typed match vs the other system (recovered FN -> TP, lost TP).
* :func:`prediction_novelty`: per predicted event of the other system, whether B06 predicted the same event
  (same type and evidence overlap coefficient >= the evaluator threshold, computed between predictions only)
  and the evaluator-side label (TP / FP kinds): "new FP" = an FP with no B06 counterpart.
* :func:`headline_table`: the metrics the owner asked for, side by side."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from se363_baseline.evaluation import event_item, evidence_score

from se363_experiment_b.analysis.systems import System

COST_RECORD = "experiments/outputs/experiment_b/_posthoc_costs/b08_b09_gpu_cost.json"


def headline_table(systems: Mapping[str, System]) -> pd.DataFrame:
    rows = []
    for eid, s in systems.items():
        m = s.metrics
        t, d = m["typed_event_micro"], m["event_detection_micro"]
        ci = m.get("bootstrap", {}).get("typed_event_micro_f1", {}).get("ci95") or [None, None]
        rows.append(
            {
                "experiment_id": eid,
                "typed_precision": t["precision"],
                "typed_recall": t["recall"],
                "typed_f1": t["f1"],
                "typed_f1_ci_lo": ci[0],
                "typed_f1_ci_hi": ci[1],
                "tp": t["tp"],
                "fp": t["fp"],
                "fn": t["fn"],
                "detection_precision": d["precision"],
                "detection_recall": d["recall"],
                "detection_f1": d["f1"],
                "participants_matched_f1": m["participants_on_detection_matches"]["f1"],
                "participants_e2e_f1": m["participants_end_to_end"]["f1"],
                "exact_verbatim_grounding_rate": m.get("exact_verbatim_grounding_rate"),
                "ungrounded_evidence_rate": m.get("ungrounded_evidence_rate"),
                "zero_event_fp_rate": m.get("zero_event_false_positive_rate"),
                "event_count_mae": m.get("event_count_mae"),
                "predicted_events": t["tp"] + t["fp"],
            }
        )
    return pd.DataFrame(rows)


def transitions(refs: pd.DataFrame, base: str, other: str) -> pd.DataFrame:
    """One row per reference event: typed match in ``base`` and ``other``, and the transition."""
    cols = ["event_id", "article_id", "event_type", "length_bin", "event_count_bin", "position", "position_rank"]
    a = refs[refs.experiment_id == base].set_index("event_id")
    b = refs[refs.experiment_id == other].set_index("event_id")
    out = a[[c for c in cols if c != "event_id"]].copy()
    out["base_label"] = a.label
    out["other_label"] = b.label.reindex(a.index)
    out["base_tp"] = a.typed_match
    out["other_tp"] = b.typed_match.reindex(a.index).astype(bool)
    out["transition"] = [
        "kept_tp" if x and y else "lost_tp" if x else "recovered" if y else "still_fn"
        for x, y in zip(out.base_tp, out.other_tp, strict=True)
    ]
    out["comparison"] = f"{other} vs {base}"
    return out.reset_index()


def transition_summary(trans: pd.DataFrame) -> pd.DataFrame:
    t = trans.groupby(["comparison", "transition"]).size().unstack(fill_value=0)
    for c in ("kept_tp", "lost_tp", "recovered", "still_fn"):
        if c not in t:
            t[c] = 0
    t = t[["kept_tp", "lost_tp", "recovered", "still_fn"]]
    t["base_fn"] = t.recovered + t.still_fn
    t["net_tp_change"] = t.recovered - t.lost_tp
    return t.reset_index()


def prediction_novelty(
    base: System, other: System, preds: pd.DataFrame, dataset: Any, threshold: float
) -> pd.DataFrame:
    """Predicted events of ``other`` with: has a B06 counterpart (identical event, or same type and evidence overlap
    >= threshold; an identical event counts even when its evidence is not grounded)."""
    p = preds[preds.experiment_id == other.eid].copy()
    flags = []
    for r in p.itertuples():
        article = dataset.articles[r.article_id]
        ev = other.predictions[r.article_id]["events"][r.pred_index]
        item = event_item(article, ev["event_type"], ev["participants"], ev["evidence"])
        base_events = (base.predictions.get(r.article_id) or {}).get("events", [])
        key = (ev["event_type"], tuple(ev["participants"]), tuple(ev["evidence"]))
        same = any(
            (b["event_type"], tuple(b["participants"]), tuple(b["evidence"])) == key for b in base_events
        ) or any(
            b["event_type"] == ev["event_type"]
            and evidence_score(item.spans, event_item(article, b["event_type"], b["participants"], b["evidence"]).spans)
            >= threshold
            for b in base_events
        )
        flags.append(same)
    p["in_base"] = flags
    p["is_fp"] = ~p.typed_match
    return p


def novelty_summary(nov: pd.DataFrame) -> pd.DataFrame:
    g = nov.groupby("experiment_id")
    return pd.DataFrame(
        {
            "predicted": g.size(),
            "shared_with_b06": g.in_base.sum(),
            "new_vs_b06": (~nov.in_base).groupby(nov.experiment_id).sum(),
            "new_tp": (nov.typed_match & ~nov.in_base).groupby(nov.experiment_id).sum(),
            "new_fp": (nov.is_fp & ~nov.in_base).groupby(nov.experiment_id).sum(),
            "shared_fp": (nov.is_fp & nov.in_base).groupby(nov.experiment_id).sum(),
        }
    ).reset_index()


def recall_groups(refs: pd.DataFrame, ids: Sequence[str]) -> pd.DataFrame:
    """Typed recall by event count bin, length bin, evidence position and main/secondary (rank 0 vs >= 1)."""
    r = refs[refs.experiment_id.isin(ids)].copy()
    r["event_role"] = r.position_rank.map(lambda k: "first event" if k == 0 else "second or later")
    rows = []
    for key in ("event_count_bin", "length_bin", "position", "event_role"):
        g = r.groupby(["experiment_id", key]).typed_match.agg(["size", "sum"]).reset_index()
        for x in g.itertuples(index=False):
            rows.append(
                {
                    "grouping": key,
                    "group": x[1],
                    "experiment_id": x[0],
                    "support": int(x[2]),
                    "tp": int(x[3]),
                    "recall": round(x[3] / x[2], 4) if x[2] else None,
                }
            )
    return pd.DataFrame(rows)


def long_secondary(refs: pd.DataFrame, ids: Sequence[str], long_bin: str) -> pd.DataFrame:
    r = refs[refs.experiment_id.isin(ids) & (refs.length_bin == long_bin) & (refs.position_rank >= 1)]
    g = r.groupby("experiment_id").typed_match.agg(["size", "sum"]).reset_index()
    g.columns = ["experiment_id", "support", "tp"]
    g["recall"] = (g.tp / g.support).round(4)
    return g


def efficiency(systems: Mapping[str, System], b06_seconds: float) -> pd.DataFrame:
    """Measured Dev generation of B08/B09 (wall time of the vLLM pass, from the run summary) vs B06 refit."""
    rows = [
        {
            "experiment_id": "B06",
            "requests": 117,
            "dev_generation_seconds": b06_seconds,
            "engine_load_seconds": None,
            "prompt_tokens": None,
            "completion_tokens": None,
        }
    ]
    for eid in ("B08", "B09"):
        s = systems[eid].summary
        rows.append(
            {
                "experiment_id": eid,
                "requests": s["chunks"]["requests"],
                "dev_generation_seconds": s["timing"]["seconds"],
                "engine_load_seconds": s["engine_load_seconds"],
                "prompt_tokens": s["tokens"]["prompt"],
                "completion_tokens": s["tokens"]["completion"],
            }
        )
    t = pd.DataFrame(rows)
    t["seconds_per_article"] = (t.dev_generation_seconds / 115).round(4)
    return t


def cost_record(root: Path) -> dict[str, Any]:
    return json.loads((Path(root) / COST_RECORD).read_text(encoding="utf-8"))
