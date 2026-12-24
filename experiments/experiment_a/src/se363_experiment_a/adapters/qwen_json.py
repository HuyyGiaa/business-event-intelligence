"""Article + instruction -> structured JSON target for the generative Qwen3 experiments (A07, A08), and the
round trip back to character spans through the Initial Baseline A0 extraction policy.

The A0 policy (unchanged): the model lists each distinct (text, label, field) once; the system labels every
occurrence of that text in the field (``se363_nlp_core.alignment.align_entities``). A gold annotation that
labels only some occurrences of a string, or two overlapping spans, cannot be produced by any output under
this policy; :func:`policy_round_trip` measures that ceiling on gold targets."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from typing import Any

from se363_nlp_core.alignment import align_entities
from se363_nlp_core.contracts import ENTITY_LABELS, FIELDS, Article, ArticleAnnotation
from se363_nlp_core.parsing import parse_entities

from se363_experiment_a.data import Dataset


def target_entities(
    article: Article, reference: ArticleAnnotation, window: tuple[int, int] | None = None
) -> list[dict[str, str]]:
    """Distinct gold (text, label, field) in reading order: all title mentions (the title is shown in every
    chunk) and the clean_content mentions inside ``window``."""
    start, end = window or (0, len(article.clean_content))
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for m in sorted(reference.entities, key=lambda m: (FIELDS.index(m.field), m.start, m.end)):
        if m.field == "clean_content" and not (start <= m.start and m.end <= end):
            continue
        key = (m.text, m.label, m.field)
        if key not in seen:
            seen.add(key)
            out.append({"text": m.text, "label": m.label, "field": m.field})
    return out


def target_json(article: Article, reference: ArticleAnnotation, window: tuple[int, int] | None = None) -> str:
    return json.dumps({"entities": target_entities(article, reference, window)}, ensure_ascii=False)


def policy_round_trip(
    article: Article, reference: ArticleAnnotation, window: tuple[int, int] | None = None
) -> dict[str, Any]:
    """Gold target -> A0 alignment -> spans, compared with the gold spans of the same window."""
    start, end = window or (0, len(article.clean_content))
    parsed = parse_entities(json.loads(target_json(article, reference, window)))
    windows = {"title": (0, len(article.title)), "clean_content": (start, end)}
    mentions, report = align_entities(article, parsed.candidates, windows)
    gold = {m.key() for m in reference.entities if m.field == "title" or (start <= m.start and m.end <= end)}
    back = {m.key() for m in mentions}
    return {
        "gold": len(gold),
        "recovered": len(gold & back),
        "lost": sorted(gold - back),
        "extra": sorted(back - gold),
        "unaligned": len(report.unaligned),
        "overlap_dropped": report.overlap_dropped,
    }


def policy_report(dataset: Dataset, ids: Sequence[str]) -> dict[str, Any]:
    """Ceiling of the A0 extraction policy on gold targets (whole articles, one window)."""
    gold = rec = extra = 0
    lost_labels: Counter = Counter()
    extra_labels: Counter = Counter()
    exact_articles = 0
    examples = []
    for aid in ids:
        rt = policy_round_trip(dataset.articles[aid], dataset.references[aid])
        gold += rt["gold"]
        rec += rt["recovered"]
        extra += len(rt["extra"])
        lost_labels.update(k[3] for k in rt["lost"])
        extra_labels.update(k[3] for k in rt["extra"])
        exact_articles += not rt["lost"] and not rt["extra"]
        text = dataset.articles[aid]
        for k in rt["extra"][:2]:
            if len(examples) < 30:
                examples.append(
                    {
                        "article_id": aid,
                        "kind": "extra_occurrence",
                        "field": k[0],
                        "start": k[1],
                        "end": k[2],
                        "label": k[3],
                        "text": text.text(k[0])[k[1] : k[2]],
                    }
                )
    return {
        "articles": len(ids),
        "gold_spans": gold,
        "recovered_exactly": rec,
        "recovered_rate": round(rec / gold, 6) if gold else None,
        "lost_by_label": dict(sorted(lost_labels.items())),
        "extra_spans_from_unlabelled_occurrences": extra,
        "extra_by_label": dict(sorted(extra_labels.items())),
        "articles_exact": exact_articles,
        "examples": examples,
    }


def select_examples(
    dataset: Dataset, train_ids: Sequence[str], k: int, max_content_chars: int, seed: int
) -> tuple[list[str], dict[str, Any]]:
    """Deterministic few-shot selection from Train only: short articles whose gold target round-trips exactly
    under the A0 policy, ranked by sha256(seed:article_id); greedy until ``k`` examples cover all labels."""
    candidates = []
    for aid in train_ids:
        art, ref = dataset.articles[aid], dataset.references[aid]
        if not ref.entities or len(art.clean_content) > max_content_chars:
            continue
        rt = policy_round_trip(art, ref)
        if rt["lost"] or rt["extra"]:
            continue
        candidates.append(aid)
    rank = sorted(candidates, key=lambda a: hashlib.sha256(f"{seed}:{a}".encode()).hexdigest())
    chosen: list[str] = []
    covered: set[str] = set()
    for aid in rank:  # first pass: each pick must add a label not yet covered
        labels = {m.label for m in dataset.references[aid].entities}
        if labels - covered and len(chosen) < k:
            chosen.append(aid)
            covered |= labels
    for aid in rank:
        if len(chosen) >= k:
            break
        if aid not in chosen:
            chosen.append(aid)
    if set(ENTITY_LABELS) - covered:
        raise ValueError(f"few-shot examples do not cover {sorted(set(ENTITY_LABELS) - covered)}")
    info = {
        "pool": "train",
        "candidates": len(candidates),
        "k": k,
        "max_content_chars": max_content_chars,
        "seed": seed,
        "article_ids": chosen,
        "labels_covered": sorted(covered),
    }
    return chosen, info
