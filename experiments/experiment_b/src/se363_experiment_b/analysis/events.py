"""Event-level diagnostics built on the evaluator's own matching (``event_item`` + ``match_events`` of
eval-v3, same threshold and participant weight, failed articles scored with no predictions as the evaluator
does). Official numbers stay the evaluator's; these tables only explain them, and :func:`check_counts` proves
that they add up to the official typed / detection TP, FP and FN.

Error labels (diagnostic, one primary label per unit, so nothing is counted twice *within a side*):

reference side (explains FN; one label per reference event)
  ``correct``           typed match (TP)
  ``invalid_output``    the system produced no parsable output for the article (status failed / missing)
  ``wrong_type``        detection-matched to a prediction of another type
  ``evidence_mismatch`` not detection-matched although the article has an unmatched prediction of the same
                        type: the event kind was predicted but its evidence overlaps the reference < threshold
  ``missing``           no prediction of the same type left in the article
  ``other_ambiguous``   detection-matched with the same type but not in the typed assignment (assignment tie)

prediction side (explains FP; one label per predicted event)
  ``correct``, ``wrong_type`` (the same pairs as above, seen from the prediction),
  ``duplicate``         unmatched, but its evidence overlaps (>= threshold) a reference already matched
                        (the evaluator's ``redundant`` flag)
  ``evidence_mismatch`` unmatched, same type as an unmatched reference event of the article
  ``spurious``          anything else (``ungrounded`` marks predictions whose evidence is not in the text)
  ``other_ambiguous``   detection-matched with the same type but not in the typed assignment

A ``wrong_type`` pair is one FN and one FP for the typed metric, so the two sides are reported separately and
never summed."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
from se363_baseline.evaluation import bin_label, event_item, evidence_score, match_events

from se363_experiment_b.analysis.systems import System

REF_LABELS = ("correct", "wrong_type", "evidence_mismatch", "missing", "invalid_output", "other_ambiguous")
PRED_LABELS = ("correct", "wrong_type", "duplicate", "evidence_mismatch", "spurious", "other_ambiguous")
EVENT_TYPES = ("earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other")


def position_bucket(article: Any, item: Any) -> tuple[str, float | None]:
    """Where the event's first grounded reference excerpt starts: ``title``, or the third of ``clean_content``
    (``start`` / ``middle`` / ``end``); ``ungrounded`` when no excerpt is found in the article."""
    spans = [s for s in item.first_spans if s is not None]
    if not spans:
        return "ungrounded", None
    if any(s.field == "title" for s in spans) and not any(s.field == "clean_content" for s in spans):
        return "title", 0.0
    content = [s for s in spans if s.field == "clean_content"]
    first = min(s.start for s in content)
    rel = first / max(1, len(article.clean_content))
    return ("start" if rel < 1 / 3 else "middle" if rel < 2 / 3 else "end"), round(rel, 4)


def event_tables(system: System, dataset: Any, ev: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(reference events, predicted events) of one system on Dev, one row per event."""
    thr, w_p = ev.evidence_overlap_threshold, ev.participant_weight
    ref_rows, pred_rows = [], []
    for aid in dataset.ids("dev"):
        article = dataset.articles[aid]
        gold = [event_item(article, e.event_type, e.participants, e.evidence) for e in dataset.references[aid].events]
        row = system.predictions.get(aid)
        state = "missing" if row is None else str(row.get("status"))
        pred = (
            []
            if row is None or state == "failed"
            else [event_item(article, e["event_type"], e["participants"], e["evidence"]) for e in row["events"]]
        )
        d = match_events(gold, pred, thr, w_p, typed=False)
        t = match_events(gold, pred, thr, w_p, typed=True)
        d_g, d_p = dict(d), {pi: gi for gi, pi in d}
        t_g, t_p = dict(t), {pi: gi for gi, pi in t}
        unmatched_pred_types = Counter(p.event_type for pi, p in enumerate(pred) if pi not in d_p)
        unmatched_ref_types = Counter(g.event_type for gi, g in enumerate(gold) if gi not in d_g)
        chars = len(article.clean_content)
        common = {
            "experiment_id": system.eid,
            "article_id": aid,
            "source": article.source,
            "leakage_group": dataset.groups.get(aid, aid),
            "content_chars": chars,
            "length_bin": bin_label(chars, ev.length_bin_edges),
            "reference_events": len(gold),
            "event_count_bin": bin_label(len(gold), ev.event_count_bin_edges),
            "predicted_events": len(pred),
            "article_status": state,
        }
        # rank of each reference event by its position in the article (0 = earliest); a proxy for main vs
        # secondary events, since the reference list order is not defined by the guidelines
        pos = [position_bucket(article, g) for g in gold]
        order = sorted(range(len(gold)), key=lambda i: (pos[i][1] is None, pos[i][1] or 0.0, i))
        rank = {gi: r for r, gi in enumerate(order)}
        for gi, g in enumerate(gold):
            if gi in t_g:
                label = "correct"
            elif state in ("failed", "missing"):
                label = "invalid_output"
            elif gi in d_g:
                label = "wrong_type" if pred[d_g[gi]].event_type != g.event_type else "other_ambiguous"
            elif unmatched_pred_types.get(g.event_type):
                label = "evidence_mismatch"
            else:
                label = "missing"
            ref_rows.append(
                {
                    **common,
                    "ref_index": gi,
                    "event_id": f"{aid}#{gi}",
                    "event_type": g.event_type,
                    "n_participants": len(g.participants),
                    "position": pos[gi][0],
                    "relative_position": pos[gi][1],
                    "position_rank": rank[gi],
                    "typed_match": gi in t_g,
                    "detection_match": gi in d_g,
                    "matched_pred_type": pred[d_g[gi]].event_type if gi in d_g else None,
                    "label": label,
                }
            )
        for pi, p in enumerate(pred):
            grounded = any(s is not None for s in p.first_spans)
            if pi in t_p:
                label = "correct"
            elif pi in d_p:
                label = "wrong_type" if gold[d_p[pi]].event_type != p.event_type else "other_ambiguous"
            elif any(evidence_score(p.spans, gold[gi].spans) >= thr for gi in d_g):
                label = "duplicate"
            elif unmatched_ref_types.get(p.event_type):
                label = "evidence_mismatch"
            else:
                label = "spurious"
            pred_rows.append(
                {
                    **common,
                    "pred_index": pi,
                    "event_type": p.event_type,
                    "n_participants": len(p.participants),
                    "n_excerpts": len(p.evidence),
                    "evidence_chars": sum(len(x) for x in p.evidence),
                    "grounded": grounded,
                    "typed_match": pi in t_p,
                    "detection_match": pi in d_p,
                    "matched_ref_type": gold[d_p[pi]].event_type if pi in d_p else None,
                    "label": label,
                }
            )
    return pd.DataFrame(ref_rows), pd.DataFrame(pred_rows)


def all_tables(systems: Mapping[str, System], dataset: Any, ev: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
    refs, preds = zip(*(event_tables(s, dataset, ev) for s in systems.values()), strict=True)
    return pd.concat(refs, ignore_index=True), pd.concat(preds, ignore_index=True)


def check_counts(systems: Mapping[str, System], refs: pd.DataFrame, preds: pd.DataFrame) -> pd.DataFrame:
    """Per system: TP / FP / FN derived from the event tables vs the official evaluator metrics."""
    rows = []
    for eid, s in systems.items():
        r, p = refs[refs.experiment_id == eid], preds[preds.experiment_id == eid]
        got = {
            "typed": (int(r.typed_match.sum()), int((~p.typed_match).sum()), int((~r.typed_match).sum())),
            "detection": (
                int(r.detection_match.sum()),
                int((~p.detection_match).sum()),
                int((~r.detection_match).sum()),
            ),
        }
        want = {
            "typed": tuple(s.metrics["typed_event_micro"][k] for k in ("tp", "fp", "fn")),
            "detection": tuple(s.metrics["event_detection_micro"][k] for k in ("tp", "fp", "fn")),
        }
        rows.append(
            {
                "experiment_id": eid,
                **{f"{b}_{k}": v for b in got for k, v in zip(("tp", "fp", "fn"), got[b], strict=True)},
                "official_typed": want["typed"],
                "official_detection": want["detection"],
                "identical": got == want,
            }
        )
    return pd.DataFrame(rows)


def label_counts(frame: pd.DataFrame, labels: Sequence[str]) -> pd.DataFrame:
    t = frame.groupby(["experiment_id", "label"]).size().unstack(fill_value=0)
    for lab in labels:
        if lab not in t:
            t[lab] = 0
    t = t[list(labels)]
    t["total"] = t.sum(axis=1)
    return t


def per_type(systems: Mapping[str, System]) -> pd.DataFrame:
    """Official per-type P / R / F1 / TP / FP / FN / support (evaluator ``typed_per_type``)."""
    rows = []
    for eid, s in systems.items():
        for t in EVENT_TYPES:
            v = s.metrics["typed_per_type"].get(t, {})
            rows.append(
                {
                    "experiment_id": eid,
                    "event_type": t,
                    **{k: v.get(k) for k in ("precision", "recall", "f1", "tp", "fp", "fn", "support")},
                }
            )
    return pd.DataFrame(rows)


def by_group(systems: Mapping[str, System], key: str) -> pd.DataFrame:
    """Per article group (``length_bin`` / ``event_count_bin`` / ``source``) from the official article rows:
    typed P/R/F1, TP/FP/FN, articles, reference and predicted events, count error (signed and absolute),
    exact count rate, under/over-generation rate."""
    out = []
    for eid, s in systems.items():
        df = pd.DataFrame(s.article_rows)
        for g, sub in df.groupby(key):
            tp, fp, fn = int(sub.typed_tp.sum()), int(sub.typed_fp.sum()), int(sub.typed_fn.sum())
            p = tp / (tp + fp) if tp + fp else 0.0
            r = tp / (tp + fn) if tp + fn else None
            diff = sub.predicted_events - sub.reference_events
            out.append(
                {
                    "experiment_id": eid,
                    key: g,
                    "articles": len(sub),
                    "reference_events": int(sub.reference_events.sum()),
                    "predicted_events": int(sub.predicted_events.sum()),
                    "tp": tp,
                    "fp": fp,
                    "fn": fn,
                    "precision": round(p, 4) if tp + fp else None,
                    "recall": None if r is None else round(r, 4),
                    "f1": round(2 * tp / (2 * tp + fp + fn), 4) if (2 * tp + fp + fn) else None,
                    "count_mae": round(float(diff.abs().mean()), 4),
                    "count_bias": round(float(diff.mean()), 4),
                    "exact_count_rate": round(float((diff == 0).mean()), 4),
                    "under_rate": round(float((diff < 0).mean()), 4),
                    "over_rate": round(float((diff > 0).mean()), 4),
                }
            )
    return pd.DataFrame(out)


def recall_by(refs: pd.DataFrame, key: str) -> pd.DataFrame:
    """Typed recall of reference events grouped by an event attribute (e.g. ``position``, ``position_rank``)."""
    g = refs.groupby(["experiment_id", key])
    t = g.agg(support=("typed_match", "size"), tp=("typed_match", "sum"), detected=("detection_match", "sum"))
    t["recall"] = (t.tp / t.support).round(4)
    t["detection_recall"] = (t.detected / t.support).round(4)
    t["fn"] = t.support - t.tp
    return t.reset_index()


def confusion(system: System) -> pd.DataFrame:
    """The evaluator's event-type confusion (detection matches; MISSING / SPURIOUS rows and columns)."""
    c = system.metrics["event_type_confusion"]
    rows = list(EVENT_TYPES) + ["SPURIOUS"]
    cols = list(EVENT_TYPES) + ["MISSING"]
    return pd.DataFrame([[int(c.get(r, {}).get(k, 0)) for k in cols] for r in rows], index=rows, columns=cols)
