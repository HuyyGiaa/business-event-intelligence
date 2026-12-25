"""Evaluation of A0/B0 predictions against the LLM-generated reference annotations (eval v3).

Independent of the inference code: it reads prediction dicts, reference records and articles only.
The full protocol, its rationale and the Train calibration are in ``EVALUATION_PROTOCOL_vi.md``;
parameters come from the ``[evaluation]`` table of the config and were fixed before any Dev run.

Assignment (A0 overlap, B0 detection and typed matching) is one-to-one and optimal: it maximises the
number of matched pairs first and the summed pair score second (``max_cardinality_assignment``).

A0 - strict key (article, field, start, end, label); overlap = same field and label, any character
overlap, pair score = IoU. Failed articles keep all reference mentions as FN.

B0 - evidence excerpts are grounded at every occurrence (exact -> NFC/whitespace -> lower-case).
evidence_score = max overlap coefficient (overlap / shorter span) over grounded span pairs in the same
field; participant_similarity = Jaccard of normalised name sets (two empty sets -> 1).
pair_score = (1 - w_p) * evidence_score + w_p * participant_similarity. A pair is admissible when
evidence_score >= threshold; typed matching also requires equal event types. Detection matching ignores
the type, so detection errors and classification errors are reported separately.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment
from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, FIELDS, Article, ArticleAnnotation
from se363_nlp_core.evidence import GroundedSpan, ground_excerpt, ground_excerpt_all

from se363_baseline.config import EvalConfig

REFERENCE_NOTE = "preliminary scores against LLM-generated reference annotations, not human-verified gold"
TOKEN_RE = re.compile(r"\w+", re.UNICODE)


# ------------------------------------------------------------------------------------------ common


def prf(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def f1_from(tp: float, fp: float, fn: float) -> float:
    denominator = 2 * tp + fp + fn
    return 2 * tp / denominator if denominator else 0.0


def macro_f1(scores: Mapping[str, Mapping[str, Any]]) -> tuple[float, list[str]]:
    """Mean F1 over classes that have reference support or predictions."""
    used = [k for k, s in scores.items() if s["tp"] + s["fp"] + s["fn"] > 0]
    return (round(sum(scores[k]["f1"] for k in used) / len(used), 4) if used else 0.0), used


def max_cardinality_assignment(scores: Sequence[Sequence[float | None]]) -> list[tuple[int, int]]:
    """Optimal one-to-one assignment. ``scores[i][j]`` is a pair score in [0, 1], or None when the pair
    is not admissible. Maximises the number of pairs, then the summed score: every admissible pair gets
    a bonus larger than any possible score total, so one more pair always wins."""
    n = len(scores)
    m = len(scores[0]) if n else 0
    if n == 0 or m == 0:
        return []
    bonus = 1.0 + min(n, m)
    weights = np.zeros((n, m))
    allowed = np.zeros((n, m), dtype=bool)
    for i, row in enumerate(scores):
        for j, value in enumerate(row):
            if value is not None:
                weights[i, j] = bonus + float(value)
                allowed[i, j] = True
    rows, cols = linear_sum_assignment(weights, maximize=True)
    return sorted((int(i), int(j)) for i, j in zip(rows, cols, strict=True) if allowed[i, j])


def bin_label(value: float, edges: Sequence[float]) -> str:
    if not edges:
        return "all"
    if value < edges[0]:
        return f"<{edges[0]:g}"
    for low, high in zip(edges, edges[1:], strict=False):
        if low <= value < high:
            return f"[{low:g},{high:g})"
    return f">={edges[-1]:g}"


def bootstrap_micro_f1(
    rows: Sequence[Mapping[str, Any]],
    unit_of: Callable[[Mapping[str, Any]], str],
    keys: tuple[str, str, str],
    resamples: int,
    seed: int,
) -> dict[str, Any]:
    """Percentile 95% CI of micro F1, resampling units (leakage groups or articles) with replacement."""
    units: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for row in rows:
        acc = units[unit_of(row)]
        for k, key in enumerate(keys):
            acc[k] += float(row[key])
    if not units:
        return {"point": None, "ci95": [None, None], "units": 0, "resamples": resamples, "seed": seed}
    matrix = np.array(list(units.values()))
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(matrix), size=(resamples, len(matrix)))
    sums = matrix[picks].sum(axis=1)
    tp, fp, fn = sums[:, 0], sums[:, 1], sums[:, 2]
    denominator = 2 * tp + fp + fn
    f1 = np.divide(2 * tp, denominator, out=np.zeros_like(tp), where=denominator > 0)
    total = matrix.sum(axis=0)
    return {
        "point": round(f1_from(*total), 4),
        "ci95": [round(float(np.percentile(f1, 2.5)), 4), round(float(np.percentile(f1, 97.5)), 4)],
        "units": len(matrix),
        "resamples": resamples,
        "seed": seed,
    }


def _group_scores(rows: Iterable[Mapping[str, Any]], key: str, counts: tuple[str, str, str]) -> dict:
    acc: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        group = acc[str(row[key])]
        group["articles"] += 1
        for c in counts:
            group[c] += int(row[c])
    return {
        g: {"articles": c["articles"], **prf(c[counts[0]], c[counts[1]], c[counts[2]])}
        for g, c in sorted(acc.items())
    }


def _unit(ev: EvalConfig) -> Callable[[Mapping[str, Any]], str]:
    key = "leakage_group" if ev.bootstrap_unit == "leakage_group" else "article_id"
    return lambda row: str(row[key])


# ------------------------------------------------------------------------------------------------ A0

Mention = tuple[str, int, int, str, str]  # field, start, end, label, text


def _mentions(items: Iterable[Mapping[str, Any]]) -> list[Mention]:
    seen = {
        (str(m["field"]), int(m["start"]), int(m["end"]), str(m["label"]), str(m.get("text", "")))
        for m in items
    }
    return sorted(seen)


def _overlap(a: Mention, b: Mention) -> int:
    return max(0, min(a[2], b[2]) - max(a[1], b[1])) if a[0] == b[0] else 0


def overlap_matches(gold: Sequence[Mention], pred: Sequence[Mention]) -> list[tuple[int, int]]:
    """One-to-one overlap matching: same field and label, any overlap; pair score = character IoU."""
    scores: list[list[float | None]] = []
    for g in gold:
        row: list[float | None] = []
        for p in pred:
            inter = _overlap(g, p) if g[3] == p[3] else 0
            union = max(g[2], p[2]) - min(g[1], p[1])
            row.append(inter / union if inter > 0 else None)
        scores.append(row)
    return max_cardinality_assignment(scores)


def a0_error_category(item: Mention, others: Sequence[Mention]) -> str:
    """Diagnostic category of a strict-unmatched mention relative to the other side."""
    if any(o[:3] == item[:3] for o in others):
        return "label"
    overlapping = [o for o in others if _overlap(item, o) > 0]
    if any(o[3] == item[3] for o in overlapping):
        return "boundary"
    if overlapping:
        return "label_and_boundary"
    return "no_overlap"


def evaluate_a0(
    predictions: Mapping[str, Mapping[str, Any]],
    references: Mapping[str, ArticleAnnotation],
    articles: Mapping[str, Article],
    article_ids: Sequence[str],
    ev: EvalConfig,
    groups: Mapping[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (metrics, per-article rows, error records)."""
    strict = {label: Counter() for label in ENTITY_LABELS}
    overlap = {label: Counter() for label in ENTITY_LABELS}
    confusion: dict[str, Counter] = {label: Counter() for label in ENTITY_LABELS}
    no_errors = dict.fromkeys(("label", "boundary", "label_and_boundary", "no_overlap"), 0)
    categories = {"spurious": Counter(no_errors), "missing": Counter(no_errors)}
    status = Counter()
    counts = Counter()
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for article_id in article_ids:
        article = articles[article_id]
        chars = len(article.clean_content)
        gold = _mentions(m.to_dict() for m in references[article_id].entities)
        pred_row = predictions.get(article_id)
        state = "missing" if pred_row is None else str(pred_row.get("status"))
        status[state] += 1
        pred = [] if pred_row is None or state == "failed" else _mentions(pred_row["entities"])
        alignment = {} if pred_row is None else pred_row.get("alignment", {})
        for key in ("returned", "invalid", "unaligned", "duplicates", "label_conflicts", "field_corrected"):
            counts[key] += int(alignment.get(key, 0))
        counts["overlap_dropped"] += int(alignment.get("overlap_dropped_within_chunk", 0)) + int(
            alignment.get("overlap_dropped_in_merge", 0)
        )
        gold_keys = {g[:4] for g in gold}
        pred_keys = {p[:4] for p in pred}
        a = Counter()
        for label in ENTITY_LABELS:
            g = {k for k in gold_keys if k[3] == label}
            p = {k for k in pred_keys if k[3] == label}
            strict[label].update(tp=len(g & p), fp=len(p - g), fn=len(g - p))
            a.update(tp=len(g & p), fp=len(p - g), fn=len(g - p))
        matches = overlap_matches(gold, pred)
        matched_g = {gi for gi, _ in matches}
        matched_p = {pi for _, pi in matches}
        for gi, g in enumerate(gold):
            overlap[g[3]]["tp" if gi in matched_g else "fn"] += 1
        for pi, p in enumerate(pred):
            if pi not in matched_p:
                overlap[p[3]]["fp"] += 1
        boundary = sum(1 for gi, pi in matches if gold[gi][:4] != pred[pi][:4])
        pred_label_by_span = {p[:3]: p[3] for p in pred}
        for g in gold:
            pl = pred_label_by_span.get(g[:3])
            if pl is not None and pl != g[3]:
                confusion[g[3]][pl] += 1
        for side, items, others, keys in (
            ("missing", gold, pred, pred_keys),
            ("spurious", pred, gold, gold_keys),
        ):
            for item in items:
                if item[:4] in keys:
                    continue
                category = a0_error_category(item, others)
                categories[side][category] += 1
                errors.append(
                    {
                        "article_id": article_id,
                        "side": side,
                        "category": category,
                        "field": item[0],
                        "start": item[1],
                        "end": item[2],
                        "label": item[3],
                        "text": item[4],
                    }
                )
        if pred_row is not None:
            for item in pred_row.get("unaligned_items", []):
                errors.append(
                    {
                        "article_id": article_id,
                        "side": "ungrounded",
                        "category": "unaligned",
                        "field": item.get("field"),
                        "label": item.get("label"),
                        "text": item.get("text"),
                    }
                )
        density = 1000 * len(gold) / max(1, chars)
        rows.append(
            {
                "article_id": article_id,
                "source": article.source,
                "leakage_group": groups.get(article_id, article_id),
                "status": state,
                "n_chunks": 0 if pred_row is None else pred_row.get("n_chunks"),
                "content_chars": chars,
                "length_bin": bin_label(chars, ev.length_bin_edges),
                "reference_mentions": len(gold),
                "entity_density_per_1k_chars": round(density, 3),
                "entity_density_bin": bin_label(density, ev.entity_density_bin_edges),
                "predicted_mentions": len(pred),
                **prf(a["tp"], a["fp"], a["fn"]),
                "overlap_tp": len(matches),
                "overlap_fp": len(pred) - len(matches),
                "overlap_fn": len(gold) - len(matches),
                "boundary_matches": boundary,
                "ungrounded": int(alignment.get("unaligned", 0)),
                "duplicates_removed": int(alignment.get("duplicates", 0)),
            }
        )
    label_scores = {
        label: {**prf(c["tp"], c["fp"], c["fn"]), "support": c["tp"] + c["fn"]} for label, c in strict.items()
    }
    overlap_scores = {
        label: {**prf(c["tp"], c["fp"], c["fn"]), "support": c["tp"] + c["fn"]}
        for label, c in overlap.items()
    }
    s_macro, s_used = macro_f1(label_scores)
    o_macro, _ = macro_f1(overlap_scores)
    total, o_total = Counter(), Counter()
    for c in strict.values():
        total.update(c)
    for c in overlap.values():
        o_total.update(c)
    n = len(article_ids)
    failed = status["failed"] + status["missing"]
    unit = _unit(ev)
    metrics = {
        "articles": n,
        "reference_status": REFERENCE_NOTE,
        "article_status": dict(status),
        "primary_metric": "strict_micro_f1",
        "strict_micro": prf(total["tp"], total["fp"], total["fn"]),
        "strict_macro_f1": s_macro,
        "macro_labels": s_used,
        "strict_per_label": label_scores,
        "overlap_micro": prf(o_total["tp"], o_total["fp"], o_total["fn"]),
        "overlap_macro_f1": o_macro,
        "overlap_per_label": overlap_scores,
        "boundary_errors": {
            "overlap_matched_not_strict": sum(r["boundary_matches"] for r in rows),
            "spurious_by_category": dict(categories["spurious"]),
            "missing_by_category": dict(categories["missing"]),
        },
        "label_confusion_exact_span": {g: dict(c) for g, c in confusion.items()},
        "ungrounded_entities": counts["unaligned"],
        "duplicate_entities_removed": counts["duplicates"],
        "invalid_items": counts["invalid"],
        "label_conflicts_removed": counts["label_conflicts"],
        "overlap_conflicts_removed": counts["overlap_dropped"],
        "model_items_returned": counts["returned"],
        "article_failure_rate": round(failed / n, 4) if n else 0.0,
        "article_any_failure_rate": round((failed + status["partial"]) / n, 4) if n else 0.0,
        "by_source": _group_scores(rows, "source", ("tp", "fp", "fn")),
        "by_length": _group_scores(rows, "length_bin", ("tp", "fp", "fn")),
        "by_entity_density": _group_scores(rows, "entity_density_bin", ("tp", "fp", "fn")),
        "bootstrap": {
            "unit": ev.bootstrap_unit,
            "strict_micro_f1": bootstrap_micro_f1(
                rows, unit, ("tp", "fp", "fn"), ev.bootstrap_resamples, ev.bootstrap_seed
            ),
            "overlap_micro_f1": bootstrap_micro_f1(
                rows,
                unit,
                ("overlap_tp", "overlap_fp", "overlap_fn"),
                ev.bootstrap_resamples,
                ev.bootstrap_seed,
            ),
        },
    }
    return metrics, rows, errors


# ------------------------------------------------------------------------------------------------ B0


def normalize_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).casefold().split()).strip(" .,;:")


@dataclass(frozen=True)
class EventItem:
    event_type: str
    participants: frozenset[str]
    raw_participants: tuple[str, ...]
    evidence: tuple[str, ...]
    spans: tuple[GroundedSpan, ...]  # every grounded occurrence of every excerpt
    first_spans: tuple[GroundedSpan | None, ...]  # first occurrence per excerpt (None = ungrounded)


def event_item(
    article: Article, event_type: str, participants: Sequence[str], evidence: Sequence[str]
) -> EventItem:
    spans: list[GroundedSpan] = []
    for excerpt in evidence:
        spans.extend(ground_excerpt_all(article, excerpt))
    return EventItem(
        event_type,
        frozenset(n for n in (normalize_name(p) for p in participants) if n),
        tuple(participants),
        tuple(evidence),
        tuple(spans),
        tuple(ground_excerpt(article, e) for e in evidence),
    )


def evidence_score(a: Sequence[GroundedSpan], b: Sequence[GroundedSpan]) -> float:
    """Max overlap coefficient (overlap / shorter span) over span pairs in the same field."""
    best = 0.0
    for x in a:
        for y in b:
            if x.field != y.field:
                continue
            shorter = min(x.end - x.start, y.end - y.start)
            inter = min(x.end, y.end) - max(x.start, y.start)
            if shorter > 0 and inter > 0:
                best = max(best, inter / shorter)
    return best


def participant_similarity(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def match_events(
    gold: Sequence[EventItem],
    pred: Sequence[EventItem],
    threshold: float,
    participant_weight: float,
    typed: bool,
) -> list[tuple[int, int]]:
    scores: list[list[float | None]] = []
    for g in gold:
        row: list[float | None] = []
        for p in pred:
            e = evidence_score(p.spans, g.spans)
            if (typed and g.event_type != p.event_type) or e < threshold:
                row.append(None)
                continue
            sim = participant_similarity(g.participants, p.participants)
            row.append((1 - participant_weight) * e + participant_weight * sim)
        scores.append(row)
    return max_cardinality_assignment(scores)


def _token_ids(article: Article, span: GroundedSpan) -> set[tuple[str, int]]:
    text = article.text(span.field)
    return {
        (span.field, m.start())
        for m in TOKEN_RE.finditer(text)
        if m.start() < span.end and m.end() > span.start
    }


def evidence_token_counts(article: Article, gold: EventItem, pred: EventItem) -> tuple[int, int, int]:
    """Token overlap of one matched pair. Reference tokens are taken at each excerpt's first occurrence;
    each predicted excerpt uses its occurrence that overlaps the reference most; an ungrounded predicted
    excerpt contributes all of its tokens as false positives (grounding is not correctness)."""
    gold_tokens: set[tuple[str, int]] = set()
    for span in gold.first_spans:
        if span is not None:
            gold_tokens |= _token_ids(article, span)
    pred_tokens: set[tuple[str, int]] = set()
    unlocated = 0
    for excerpt in pred.evidence:
        options = ground_excerpt_all(article, excerpt)
        if not options:
            unlocated += len(TOKEN_RE.findall(excerpt))
            continue
        best = max(options, key=lambda s: (len(_token_ids(article, s) & gold_tokens), -s.start))
        pred_tokens |= _token_ids(article, best)
    return (
        len(pred_tokens & gold_tokens),
        len(pred_tokens - gold_tokens) + unlocated,
        len(gold_tokens - pred_tokens),
    )


def participant_in_text(article: Article, name: str) -> bool:
    """A participant name is grounded when its normalised form occurs in the normalised title or content."""
    target = normalize_name(name)
    if not target:
        return False
    return any(
        target in " ".join(unicodedata.normalize("NFC", article.text(f)).casefold().split()) for f in FIELDS
    )


B0_COUNTERS = (
    "cross_chunk_merged",
    "exact_duplicates_removed",
    "invalid_items",
    "matched_same_type",
    "missing_events",
    "missing_participants_on_matches",
    "participant_exact_set_match_count",
    "predicted_events_without_grounded_evidence",
    "predicted_participants",
    "redundant_predictions",
    "reference_zero_event_articles",
    "spurious_events",
    "spurious_participants_on_matches",
    "ungrounded_participants",
    "zero_event_articles_with_predictions",
)


def evaluate_b0(
    predictions: Mapping[str, Mapping[str, Any]],
    references: Mapping[str, ArticleAnnotation],
    articles: Mapping[str, Article],
    article_ids: Sequence[str],
    ev: EvalConfig,
    groups: Mapping[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (metrics, per-article rows, error records)."""
    thr, w_p = ev.evidence_overlap_threshold, ev.participant_weight
    typed = {t: Counter() for t in EVENT_TYPES}
    det = Counter()
    confusion: dict[str, Counter] = defaultdict(Counter)
    part_matched, part_e2e, tokens = Counter(), Counter(), Counter()
    grounding = Counter(dict.fromkeys(("excerpts", "exact", "normalized", "casefold", "ungrounded"), 0))
    ref_grounding = Counter(dict.fromkeys(("excerpts", "exact", "normalized", "casefold", "ungrounded"), 0))
    other = Counter(dict.fromkeys(B0_COUNTERS, 0))  # every counter is reported, zeros included
    status = Counter()
    count_errors: list[int] = []
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for article_id in article_ids:
        article = articles[article_id]
        gold = [
            event_item(article, e.event_type, e.participants, e.evidence)
            for e in references[article_id].events
        ]
        pred_row = predictions.get(article_id)
        state = "missing" if pred_row is None else str(pred_row.get("status"))
        status[state] += 1
        pred = (
            []
            if pred_row is None or state == "failed"
            else [
                event_item(article, e["event_type"], e["participants"], e["evidence"])
                for e in pred_row["events"]
            ]
        )
        if pred_row is not None:
            other["invalid_items"] += len(pred_row.get("invalid_items", []))
            other["exact_duplicates_removed"] += int(pred_row.get("exact_duplicates_removed", 0))
            other["cross_chunk_merged"] += int(pred_row.get("cross_chunk_merged", 0))
        for items, acc in ((gold, ref_grounding), (pred, grounding)):
            for item in items:
                for span in item.first_spans:
                    acc["excerpts"] += 1
                    acc["ungrounded" if span is None else span.method] += 1
        for p in pred:
            if not any(s is not None for s in p.first_spans):
                other["predicted_events_without_grounded_evidence"] += 1
            for name in p.raw_participants:
                other["predicted_participants"] += 1
                if not participant_in_text(article, name):
                    other["ungrounded_participants"] += 1
                    errors.append(
                        {
                            "article_id": article_id,
                            "kind": "ungrounded_participant",
                            "event_type": p.event_type,
                            "participant": name,
                        }
                    )
        d_matches = match_events(gold, pred, thr, w_p, typed=False)
        t_matches = match_events(gold, pred, thr, w_p, typed=True)
        d_g, d_p = {gi for gi, _ in d_matches}, {pi for _, pi in d_matches}
        t_g, t_p = {gi for gi, _ in t_matches}, {pi for _, pi in t_matches}
        det.update(tp=len(d_matches), fp=len(pred) - len(d_matches), fn=len(gold) - len(d_matches))
        for gi, g in enumerate(gold):
            typed[g.event_type]["tp" if gi in t_g else "fn"] += 1
        for pi, p in enumerate(pred):
            if pi not in t_p:
                typed[p.event_type]["fp"] += 1
        same_type = 0
        for gi, pi in d_matches:
            g, p = gold[gi], pred[pi]
            confusion[g.event_type][p.event_type] += 1
            same_type += int(g.event_type == p.event_type)
            part_matched.update(
                tp=len(g.participants & p.participants),
                fp=len(p.participants - g.participants),
                fn=len(g.participants - p.participants),
            )
            other["participant_exact_set_match_count"] += int(g.participants == p.participants)
            tp_, fp_, fn_ = evidence_token_counts(article, g, p)
            tokens.update(tp=tp_, fp=fp_, fn=fn_)
            if g.event_type != p.event_type:
                errors.append(
                    {
                        "article_id": article_id,
                        "kind": "wrong_type",
                        "reference_type": g.event_type,
                        "predicted_type": p.event_type,
                        "evidence": list(p.evidence),
                    }
                )
            if g.participants != p.participants:
                missing, spurious = (
                    sorted(g.participants - p.participants),
                    sorted(p.participants - g.participants),
                )
                other["missing_participants_on_matches"] += len(missing)
                other["spurious_participants_on_matches"] += len(spurious)
                errors.append(
                    {
                        "article_id": article_id,
                        "kind": "participant_mismatch",
                        "event_type": g.event_type,
                        "missing": missing,
                        "spurious": spurious,
                    }
                )
        other["matched_same_type"] += same_type
        for gi, g in enumerate(gold):
            if gi not in d_g:
                confusion[g.event_type]["MISSING"] += 1
                other["missing_events"] += 1
                errors.append(
                    {
                        "article_id": article_id,
                        "kind": "missing_event",
                        "reference_type": g.event_type,
                        "participants": list(g.raw_participants),
                        "evidence": list(g.evidence),
                    }
                )
        for pi, p in enumerate(pred):
            if pi not in d_p:
                confusion["SPURIOUS"][p.event_type] += 1
                other["spurious_events"] += 1
                redundant = any(evidence_score(p.spans, gold[gi].spans) >= thr for gi in d_g)
                other["redundant_predictions"] += int(redundant)
                errors.append(
                    {
                        "article_id": article_id,
                        "kind": "spurious_event",
                        "predicted_type": p.event_type,
                        "redundant": redundant,
                        "participants": list(p.raw_participants),
                        "evidence": list(p.evidence),
                    }
                )
        for gi, pi in t_matches:
            g, p = gold[gi], pred[pi]
            part_e2e.update(
                tp=len(g.participants & p.participants),
                fp=len(p.participants - g.participants),
                fn=len(g.participants - p.participants),
            )
        part_e2e["fp"] += sum(len(p.participants) for pi, p in enumerate(pred) if pi not in t_p)
        part_e2e["fn"] += sum(len(g.participants) for gi, g in enumerate(gold) if gi not in t_g)
        count_errors.append(abs(len(pred) - len(gold)))
        if not gold:
            other["reference_zero_event_articles"] += 1
            other["zero_event_articles_with_predictions"] += int(bool(pred))
        chars = len(article.clean_content)
        t_tp = len(t_matches)
        rows.append(
            {
                "article_id": article_id,
                "source": article.source,
                "leakage_group": groups.get(article_id, article_id),
                "status": state,
                "n_chunks": 0 if pred_row is None else pred_row.get("n_chunks"),
                "content_chars": chars,
                "length_bin": bin_label(chars, ev.length_bin_edges),
                "reference_events": len(gold),
                "event_count_bin": bin_label(len(gold), ev.event_count_bin_edges),
                "predicted_events": len(pred),
                "typed_tp": t_tp,
                "typed_fp": len(pred) - t_tp,
                "typed_fn": len(gold) - t_tp,
                "detection_tp": len(d_matches),
                "detection_fp": len(pred) - len(d_matches),
                "detection_fn": len(gold) - len(d_matches),
                "matched_same_type": same_type,
                **prf(t_tp, len(pred) - t_tp, len(gold) - t_tp),
            }
        )
    type_scores = {
        t: {**prf(c["tp"], c["fp"], c["fn"]), "support": c["tp"] + c["fn"]} for t, c in typed.items()
    }
    t_macro, t_used = macro_f1(type_scores)
    t_total = Counter()
    for c in typed.values():
        t_total.update(c)
    n = len(article_ids)
    failed = status["failed"] + status["missing"]
    excerpts = grounding["excerpts"]
    zero = other["reference_zero_event_articles"]
    unit = _unit(ev)

    def rate(numerator: float, denominator: float) -> float | None:
        return round(numerator / denominator, 4) if denominator else None

    metrics = {
        "articles": n,
        "reference_status": REFERENCE_NOTE,
        "matching": {
            "evidence_overlap_threshold": thr,
            "participant_weight": w_p,
            "assignment": "optimal one-to-one; maximum number of pairs, then maximum summed pair score",
        },
        "article_status": dict(status),
        "primary_metric": "typed_event_micro_f1",
        "typed_event_micro": prf(t_total["tp"], t_total["fp"], t_total["fn"]),
        "typed_event_macro_f1": t_macro,
        "macro_types": t_used,
        "typed_per_type": type_scores,
        "event_detection_micro": prf(det["tp"], det["fp"], det["fn"]),
        "matched_event_type_accuracy": rate(other["matched_same_type"], det["tp"]),
        "participants_on_detection_matches": prf(part_matched["tp"], part_matched["fp"], part_matched["fn"]),
        "participants_end_to_end": prf(part_e2e["tp"], part_e2e["fp"], part_e2e["fn"]),
        "participant_exact_set_match": rate(other["participant_exact_set_match_count"], det["tp"]),
        "evidence_tokens_on_detection_matches": prf(tokens["tp"], tokens["fp"], tokens["fn"]),
        "predicted_evidence_excerpts": excerpts,
        "exact_verbatim_grounding_rate": rate(grounding["exact"], excerpts),
        "normalized_grounding_rate": rate(grounding["normalized"] + grounding["casefold"], excerpts),
        "normalized_grounding_breakdown": {
            "whitespace_nfc": grounding["normalized"],
            "lowercase": grounding["casefold"],
        },
        "ungrounded_evidence_rate": rate(grounding["ungrounded"], excerpts),
        "reference_evidence_grounding": dict(ref_grounding),
        "event_count_mae": rate(sum(count_errors), n),
        "zero_event_false_positive_rate": rate(other["zero_event_articles_with_predictions"], zero),
        "event_type_confusion": {g: dict(c) for g, c in sorted(confusion.items())},
        "article_failure_rate": round(failed / n, 4) if n else 0.0,
        "article_any_failure_rate": round((failed + status["partial"]) / n, 4) if n else 0.0,
        "by_source": _group_scores(rows, "source", ("typed_tp", "typed_fp", "typed_fn")),
        "by_length": _group_scores(rows, "length_bin", ("typed_tp", "typed_fp", "typed_fn")),
        "by_event_count": _group_scores(rows, "event_count_bin", ("typed_tp", "typed_fp", "typed_fn")),
        "bootstrap": {
            "unit": ev.bootstrap_unit,
            "typed_event_micro_f1": bootstrap_micro_f1(
                rows, unit, ("typed_tp", "typed_fp", "typed_fn"), ev.bootstrap_resamples, ev.bootstrap_seed
            ),
            "event_detection_micro_f1": bootstrap_micro_f1(
                rows,
                unit,
                ("detection_tp", "detection_fp", "detection_fn"),
                ev.bootstrap_resamples,
                ev.bootstrap_seed,
            ),
        },
    }
    collisions = set(metrics) & set(other)
    if collisions:  # a raw counter must never overwrite a computed metric of the same name
        raise RuntimeError(f"counter names collide with metric names: {sorted(collisions)}")
    metrics.update({k: int(v) for k, v in sorted(other.items())})
    return metrics, rows, errors
