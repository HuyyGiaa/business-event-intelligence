"""B0 error analysis. Re-runs the eval-v3 matching functions (``event_item``, ``match_events``) unchanged on the
stored Dev predictions to expose what the aggregate metrics hide: the matched pairs, near misses below the
evidence threshold, participant association errors and evidence-matching edge cases.

Statuses (mutually exclusive per side):

- reference event: ``typed_tp`` (typed match) | ``wrong_type`` (detection match only) | ``missed``;
- predicted event: ``typed_tp`` | ``wrong_type`` | ``spurious``.

Typed and detection matching are two separate optimal assignments, so an event can be typed-matched without
being detection-matched (rare). The booleans ``detection_matched`` / ``typed_matched`` reproduce the stored
counts exactly (missing/spurious events are defined on detection, as in the evaluator); ``status`` is the
display category with priority typed > detection. A ``wrong_type`` pair is a typed FP and FN but a detection TP.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from se363_baseline.config import EvalConfig
from se363_baseline.evaluation import (
    EventItem,
    event_item,
    evidence_score,
    match_events,
    normalize_name,
    participant_in_text,
    participant_similarity,
)
from se363_nlp_core.contracts import Article

from advanced_eda.data import Context

LEGAL_FORM = re.compile(
    r"^(công ty cổ phần|công ty cp|công ty tnhh|ctcp|công ty|tập đoàn|ngân hàng tmcp|ngân hàng|tổng công ty)\s+"
)


def alias_key(name: str) -> str:
    """Looser name key for diagnosing surface variants: lower-case, no legal-form prefix, no parenthesis."""
    key = normalize_name(name)
    key = re.sub(r"\s*\(.*?\)\s*", " ", key).strip()
    return LEGAL_FORM.sub("", key).strip()


def is_surface_variant(a: str, b: str) -> bool:
    """True when two different normalized names are plausibly the same company written differently
    (one alias key contains the other). A heuristic candidate, not an identity decision."""
    ka, kb = alias_key(a), alias_key(b)
    if not ka or not kb or normalize_name(a) == normalize_name(b):
        return False
    return ka == kb or (min(len(ka), len(kb)) >= 3 and (ka in kb or kb in ka))


def items_for(article: Article, events: Sequence[Mapping[str, Any]] | Sequence[Any]) -> list[EventItem]:
    out = []
    for e in events:
        if isinstance(e, Mapping):
            out.append(event_item(article, e["event_type"], e.get("participants", []), e.get("evidence", [])))
        else:
            out.append(event_item(article, e.event_type, e.participants, e.evidence))
    return out


def _grounding(item: EventItem) -> str:
    methods = {s.method for s in item.first_spans if s is not None}
    if not item.first_spans or all(s is None for s in item.first_spans):
        return "ungrounded"
    if any(s is None for s in item.first_spans):
        return "partly_ungrounded"
    return "exact" if methods == {"exact"} else "normalized"


def event_tables(
    ctx: Context, predictions: Mapping[str, Mapping[str, Any]], ids: Sequence[str], ev: EvalConfig
) -> dict[str, pd.DataFrame]:
    thr, w = ev.evidence_overlap_threshold, ev.participant_weight
    gold_rows, pred_rows, pair_rows, part_rows = [], [], [], []
    for article_id in ids:
        art = ctx.articles[article_id]
        ref = ctx.references[article_id]
        gold = items_for(art, ref.events)
        p_record = predictions[article_id]
        pred = items_for(art, p_record.get("events", [])) if p_record.get("status") == "ok" else []
        det = dict(match_events(gold, pred, thr, w, typed=False))
        typ = dict(match_events(gold, pred, thr, w, typed=True))
        det_p = {p: g for g, p in det.items()}
        typ_p = {p: g for g, p in typ.items()}
        company = {normalize_name(m.text) for m in ref.entities if m.label == "COMPANY"}
        scores = [[evidence_score(p.spans, g.spans) for p in pred] for g in gold]
        for gi, g in enumerate(gold):
            best = max(scores[gi], default=0.0)
            best_j = scores[gi].index(best) if pred else None
            status = "typed_tp" if gi in typ else "wrong_type" if gi in det else "missed"
            gold_rows.append(
                {
                    "article_id": article_id,
                    "event_index": gi,
                    "event_type": g.event_type,
                    "status": status,
                    "detection_matched": gi in det,
                    "typed_matched": gi in typ,
                    "n_participants": len(g.participants),
                    "evidence_chars": sum(len(e) for e in g.evidence),
                    "best_evidence_score": round(best, 3),
                    "best_pred_type": pred[best_j].event_type if best_j is not None and best > 0 else "",
                    "near_miss": gi not in det and 0 < best < thr,
                    "any_pred_same_type": any(p.event_type == g.event_type for p in pred),
                    "matched_pred_type": pred[det[gi]].event_type if gi in det else "",
                    "evidence": " ‖ ".join(g.evidence),
                    "participants": " ; ".join(g.raw_participants),
                }
            )
        for pj, p in enumerate(pred):
            col = [scores[gi][pj] for gi in range(len(gold))]
            best = max(col, default=0.0)
            status = "typed_tp" if pj in typ_p else "wrong_type" if pj in det_p else "spurious"
            redundant = pj not in det_p and any(evidence_score(p.spans, gold[gi].spans) >= thr for gi in det)
            pred_rows.append(
                {
                    "article_id": article_id,
                    "event_index": pj,
                    "event_type": p.event_type,
                    "status": status,
                    "detection_matched": pj in det_p,
                    "typed_matched": pj in typ_p,
                    "grounding": _grounding(p),
                    "n_participants": len(p.participants),
                    "participants_not_reference_company": sum(n not in company for n in p.participants),
                    "evidence_chars": sum(len(e) for e in p.evidence),
                    "best_evidence_score": round(best, 3),
                    "redundant": redundant,
                    "near_miss": pj not in det_p and 0 < best < thr,
                    "article_has_reference_events": bool(gold),
                    "evidence": " ‖ ".join(p.evidence),
                    "participants": " ; ".join(p.raw_participants),
                }
            )
        for gi, pj in det.items():
            g, p = gold[gi], pred[pj]
            pair_rows.append(
                {
                    "article_id": article_id,
                    "gold_index": gi,
                    "pred_index": pj,
                    "gold_type": g.event_type,
                    "pred_type": p.event_type,
                    "type_correct": g.event_type == p.event_type,
                    "evidence_score": round(scores[gi][pj], 3),
                    "participant_jaccard": round(participant_similarity(g.participants, p.participants), 3),
                    "participants_exact": g.participants == p.participants,
                }
            )
            other_pred = {n for k, q in enumerate(pred) if k != pj for n in q.participants}
            other_gold = {n for k, q in enumerate(gold) if k != gi for n in q.participants}
            for name in sorted(g.participants - p.participants):
                variant = any(is_surface_variant(name, x) for x in p.participants - g.participants)
                cause = (
                    "surface_variant_of_predicted"
                    if variant
                    else "assigned_to_other_predicted_event"
                    if name in other_pred
                    else "not_extracted"
                )
                part_rows.append(
                    {
                        "article_id": article_id,
                        "gold_index": gi,
                        "side": "missing",
                        "name": name,
                        "cause": cause,
                        "event_type": g.event_type,
                    }
                )
            for name in sorted(p.participants - g.participants):
                variant = any(is_surface_variant(name, x) for x in g.participants - p.participants)
                cause = (
                    "surface_variant_of_reference"
                    if variant
                    else "participant_of_other_reference_event"
                    if name in other_gold
                    else "reference_company_not_participant"
                    if name in company
                    else "in_text_not_reference_company"
                    if participant_in_text(art, name)
                    else "ungrounded_name"
                )
                part_rows.append(
                    {
                        "article_id": article_id,
                        "gold_index": gi,
                        "side": "spurious",
                        "name": name,
                        "cause": cause,
                        "event_type": g.event_type,
                    }
                )
    return {
        "gold": pd.DataFrame(gold_rows),
        "pred": pd.DataFrame(pred_rows),
        "pairs": pd.DataFrame(pair_rows),
        "participants": pd.DataFrame(
            part_rows, columns=["article_id", "gold_index", "side", "name", "cause", "event_type"]
        ),
    }


def same_event_candidates(ctx: Context, gold: pd.DataFrame, pred: pd.DataFrame, ev: EvalConfig) -> pd.DataFrame:
    """Unmatched reference/predicted pairs of one article that share a participant (or both have none and
    the same type) but whose evidence overlap is below the threshold: possible same event described with
    different evidence. Candidates for manual review, not corrections."""
    rows = []
    missed = gold[gold["status"] == "missed"]
    spurious = pred[pred["status"] == "spurious"]
    for article_id, g_rows in missed.groupby("article_id"):
        p_rows = spurious[spurious["article_id"] == article_id]
        if p_rows.empty:
            continue
        for _, g in g_rows.iterrows():
            gp = {alias_key(x) for x in g["participants"].split(" ; ") if x}
            for _, p in p_rows.iterrows():
                pp = {alias_key(x) for x in p["participants"].split(" ; ") if x}
                shared = gp & pp
                if shared or (not gp and not pp and g["event_type"] == p["event_type"]):
                    rows.append(
                        {
                            "article_id": article_id,
                            "gold_index": g["event_index"],
                            "pred_index": p["event_index"],
                            "gold_type": g["event_type"],
                            "pred_type": p["event_type"],
                            "shared_participants": " ; ".join(sorted(shared)),
                            "gold_evidence": g["evidence"],
                            "pred_evidence": p["evidence"],
                        }
                    )
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    scores = []
    for _, r in out.iterrows():
        art = ctx.articles[r["article_id"]]
        ref = ctx.references[r["article_id"]].events[r["gold_index"]]
        g = items_for(art, [ref])[0]
        p = items_for(
            art,
            [{"event_type": r["pred_type"], "participants": [], "evidence": r["pred_evidence"].split(" ‖ ")}],
        )[0]
        scores.append(round(evidence_score(p.spans, g.spans), 3))
    out["evidence_score"] = scores
    out["below_threshold"] = out["evidence_score"] < ev.evidence_overlap_threshold
    return out


def shared_reference_evidence(ctx: Context, ids: Sequence[str], threshold: float) -> pd.DataFrame:
    """Pairs of distinct reference events in one article whose evidence overlap reaches ``threshold``."""
    rows = []
    for article_id in ids:
        art = ctx.articles[article_id]
        events = ctx.references[article_id].events
        items = items_for(art, events)
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                s = evidence_score(items[i].spans, items[j].spans)
                if s >= threshold:
                    rows.append(
                        {
                            "article_id": article_id,
                            "i": i,
                            "j": j,
                            "type_i": items[i].event_type,
                            "type_j": items[j].event_type,
                            "evidence_overlap": round(s, 3),
                        }
                    )
    return pd.DataFrame(rows, columns=["article_id", "i", "j", "type_i", "type_j", "evidence_overlap"])


# Heuristic cue groups for describing `other` events; a keyword hit is a description aid, not a label.
OTHER_CUES: dict[str, re.Pattern[str]] = {
    "market_move": re.compile(
        r"vn-index|chỉ số|điểm|phiên|giá vàng|giá dầu|tỷ giá|cổ phiếu|thanh khoản|"
        r"tăng giá|giảm giá|lao dốc|bứt phá",
        re.I,
    ),
    "monetary_operation": re.compile(r"bơm|hút ròng|thị trường mở|omo|tín phiếu|mua vàng|dự trữ", re.I),
    "award_ranking": re.compile(r"giải thưởng|vinh danh|xếp hạng|top \d|bảng xếp hạng|danh hiệu|trao giải", re.I),
    "conference_event": re.compile(
        r"hội nghị|hội thảo|diễn đàn|triển lãm|sự kiện|lễ |tọa đàm|hội chợ|festival|"
        r"chương trình",
        re.I,
    ),
    "official_release": re.compile(r"công bố|báo cáo|số liệu|thống kê|tổng cục|cục thống kê", re.I),
    "rating_action": re.compile(r"xếp hạng tín nhiệm|moody|fitch|s&p|nâng hạng|hạ bậc", re.I),
    "macro_milestone": re.compile(r"kim ngạch|xuất khẩu|nhập khẩu|gdp|fdi|lần đầu tiên|kỷ lục", re.I),
}


def cue_groups(text: str) -> list[str]:
    hits = [name for name, pattern in OTHER_CUES.items() if pattern.search(text)]
    return hits or ["no_cue"]


def primary_cue(text: str) -> str:
    """First matching cue group in priority order (specific before generic)."""
    order = (
        "rating_action",
        "monetary_operation",
        "award_ranking",
        "market_move",
        "macro_milestone",
        "conference_event",
        "official_release",
    )
    hits = set(cue_groups(text))
    return next((c for c in order if c in hits), "no_cue")


def case_pool(
    gold: pd.DataFrame,
    pred: pd.DataFrame,
    pairs: pd.DataFrame,
    participants: pd.DataFrame,
    sources: Mapping[str, str],
    seed: int,
) -> pd.DataFrame:
    """Deterministic qualitative sample: two missed reference events and two spurious predictions per type,
    every wrong-type pair (they are few) and up to six participant mismatches. Stable ``case_id``."""
    rows = []
    for event_type, group in gold[gold["status"] == "missed"].groupby("event_type", sort=True):
        for _, r in group.sample(n=min(2, len(group)), random_state=seed).iterrows():
            rows.append(
                {
                    "case_id": f"B0-miss-{r['article_id'][:8]}-g{r['event_index']}",
                    "article_id": r["article_id"],
                    "category": "missed_event",
                    "reference_type": event_type,
                    "predicted_type": "",
                    "reference_evidence": r["evidence"],
                    "predicted_evidence": "",
                    "reference_participants": r["participants"],
                    "predicted_participants": "",
                }
            )
    for event_type, group in pred[pred["status"] == "spurious"].groupby("event_type", sort=True):
        for _, r in group.sample(n=min(2, len(group)), random_state=seed).iterrows():
            rows.append(
                {
                    "case_id": f"B0-spur-{r['article_id'][:8]}-p{r['event_index']}",
                    "article_id": r["article_id"],
                    "category": "spurious_event",
                    "reference_type": "",
                    "predicted_type": event_type,
                    "reference_evidence": "",
                    "predicted_evidence": r["evidence"],
                    "reference_participants": "",
                    "predicted_participants": r["participants"],
                }
            )
    g_idx = gold.set_index(["article_id", "event_index"])
    p_idx = pred.set_index(["article_id", "event_index"])
    wrong = pairs[~pairs["type_correct"]]
    mismatched = pairs[pairs["type_correct"] & ~pairs["participants_exact"]]
    mismatched = mismatched.sample(n=min(6, len(mismatched)), random_state=seed)
    for category, frame in (("wrong_type", wrong), ("participant_mismatch", mismatched)):
        for _, r in frame.iterrows():
            g = g_idx.loc[(r["article_id"], r["gold_index"])]
            p = p_idx.loc[(r["article_id"], r["pred_index"])]
            rows.append(
                {
                    "case_id": f"B0-{category[:5]}-{r['article_id'][:8]}-g{r['gold_index']}p{r['pred_index']}",
                    "article_id": r["article_id"],
                    "category": category,
                    "reference_type": r["gold_type"],
                    "predicted_type": r["pred_type"],
                    "reference_evidence": g["evidence"],
                    "predicted_evidence": p["evidence"],
                    "reference_participants": g["participants"],
                    "predicted_participants": p["participants"],
                }
            )
    out = pd.DataFrame(rows)
    out.insert(2, "source", out["article_id"].map(sources))
    return out


def same_event_sample(candidates: pd.DataFrame, seed: int, n: int = 20) -> pd.DataFrame:
    """One candidate per (article, reference event) to avoid near-duplicate reviews, then a fixed sample."""
    if candidates.empty:
        return candidates
    first = candidates.sort_values(["article_id", "gold_index", "pred_index"]).drop_duplicates(
        ["article_id", "gold_index"]
    )
    sample = first.sample(n=min(n, len(first)), random_state=seed).sort_values(["article_id", "gold_index"])
    return sample.assign(
        case_id=[
            f"B0-same-{a[:8]}-g{g}p{p}"
            for a, g, p in zip(sample["article_id"], sample["gold_index"], sample["pred_index"], strict=True)
        ]
    )


def reference_pair_score(article: Article, annotation: Any, i: int, j: int) -> float:
    """eval-v3 evidence overlap between two reference events of one article (for duplicate checks)."""
    items = items_for(article, [annotation.events[i], annotation.events[j]])
    return evidence_score(items[0].spans, items[1].spans)


def evidence_overlap_pairs(
    ctx: Context, predictions: Mapping[str, Mapping[str, Any]], ids: Sequence[str]
) -> pd.DataFrame:
    """Every (reference event, predicted event) pair of an article with eval-v3 evidence overlap > 0."""
    rows = []
    for article_id in ids:
        art = ctx.articles[article_id]
        gold = items_for(art, ctx.references[article_id].events)
        pred = items_for(art, predictions[article_id].get("events", []))
        for gi, g in enumerate(gold):
            for pi, p in enumerate(pred):
                s = evidence_score(p.spans, g.spans)
                if s > 0:
                    rows.append(
                        {"article_id": article_id, "gold_index": gi, "pred_index": pi, "evidence_score": round(s, 3)}
                    )
    return pd.DataFrame(rows, columns=["article_id", "gold_index", "pred_index", "evidence_score"])


def event_slice(gold: pd.DataFrame, pred: pd.DataFrame, by: str, order: Sequence[Any] | None = None) -> pd.DataFrame:
    """Detection and typed recall from reference events, detection and typed precision from predicted events,
    per value of ``by``; a side without the column gets NaN. Supports are reported."""
    values = (
        list(order) if order is not None else sorted(set(gold[by].dropna()) | set(pred.get(by, pd.Series()).dropna()))
    )
    rows = []
    for v in values:
        g = gold[gold[by] == v]
        p = pred[pred[by] == v] if by in pred else pred.iloc[0:0]
        det_r = g["detection_matched"].mean() if len(g) else np.nan
        det_p = p["detection_matched"].mean() if len(p) and by in pred else np.nan
        typ_r = g["typed_matched"].mean() if len(g) else np.nan
        typ_p = p["typed_matched"].mean() if len(p) and by in pred else np.nan
        f1 = 2 * typ_r * typ_p / (typ_r + typ_p) if by in pred and typ_r + typ_p > 0 else np.nan
        rows.append(
            {
                by: v,
                "reference_events": len(g),
                "predicted_events": len(p) if by in pred else np.nan,
                "detection_recall": det_r,
                "detection_precision": det_p,
                "typed_recall": typ_r,
                "typed_precision": typ_p,
                "typed_f1": f1,
            }
        )
    return pd.DataFrame(rows)
