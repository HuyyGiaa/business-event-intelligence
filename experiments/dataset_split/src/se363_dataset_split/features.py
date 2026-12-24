"""Per-article stratification features and per-split statistics (no article text is emitted)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from statistics import median

import numpy as np

from se363_dataset_split.splitter import FeatureBlock
from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, Article, ArticleAnnotation


def length_cuts(articles: Mapping[str, Article]) -> tuple[int, int]:
    """Tertile cut points of clean_content length in characters."""
    lengths = sorted(len(a.clean_content) for a in articles.values())
    n = len(lengths)
    return lengths[n // 3], lengths[(2 * n) // 3]


def length_bin(chars: int, cuts: tuple[int, int]) -> str:
    return "short" if chars < cuts[0] else ("medium" if chars < cuts[1] else "long")


def article_features(
    article: Article, record: ArticleAnnotation, cuts: tuple[int, int]
) -> dict[str, dict[str, float]]:
    """Feature values grouped by block name."""
    n_events = len(record.events)
    return {
        "source": {article.source: 1.0},
        "entity": dict(Counter(m.label for m in record.entities)),
        "event": dict(Counter(e.event_type for e in record.events)),
        "event_count": {"zero": float(n_events == 0), "multi": float(n_events >= 2)},
        "length": {length_bin(len(article.clean_content), cuts): 1.0},
        "month": {article.published_at[:7]: 1.0},
    }


def feature_blocks(articles: Mapping[str, Article]) -> list[FeatureBlock]:
    sources = tuple(sorted({a.source for a in articles.values()}))
    months = tuple(sorted({a.published_at[:7] for a in articles.values()}))
    return [
        FeatureBlock("source", sources, 3.0),
        FeatureBlock("entity", ENTITY_LABELS, 2.0, coverage=True),
        FeatureBlock("event", EVENT_TYPES, 3.0, coverage=True),
        FeatureBlock("event_count", ("zero", "multi"), 2.0),
        FeatureBlock("length", ("short", "medium", "long"), 1.0),
        FeatureBlock("month", months, 0.5),
    ]


def group_feature_matrix(
    groups: Mapping[str, Sequence[str]],
    group_ids: Sequence[str],
    per_article: Mapping[str, dict[str, dict[str, float]]],
    blocks: Sequence[FeatureBlock],
) -> np.ndarray:
    """Rows follow ``group_ids``; columns follow ``blocks``. Group row = sum over members."""
    columns = [(b.name, c) for b in blocks for c in b.columns]
    matrix = np.zeros((len(group_ids), len(columns)))
    for row, gid in enumerate(group_ids):
        for article_id in groups[gid]:
            values = per_article[article_id]
            for col, (block, name) in enumerate(columns):
                matrix[row, col] += values.get(block, {}).get(name, 0.0)
    return matrix


def _percentiles(values: list[int]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)

    def pct(p: float) -> float:
        return float(ordered[min(len(ordered) - 1, int(p * (len(ordered) - 1) + 0.5))])

    return {
        "min": float(ordered[0]),
        "p25": pct(0.25),
        "median": float(median(ordered)),
        "p75": pct(0.75),
        "max": float(ordered[-1]),
        "mean": round(sum(ordered) / len(ordered), 1),
    }


def split_statistics(
    members: Sequence[str],
    articles: Mapping[str, Article],
    annotations: Mapping[str, ArticleAnnotation],
    cuts: tuple[int, int],
) -> dict[str, object]:
    """Descriptive statistics of one split."""
    events = Counter(e.event_type for i in members for e in annotations[i].events)
    entities = Counter(m.label for i in members for m in annotations[i].entities)
    n_events = [len(annotations[i].events) for i in members]
    dates = sorted(articles[i].published_at for i in members)
    return {
        "articles": len(members),
        "by_source": dict(sorted(Counter(articles[i].source for i in members).items())),
        "entities_by_label": {k: entities.get(k, 0) for k in ENTITY_LABELS},
        "entities_total": sum(entities.values()),
        "events_by_type": {k: events.get(k, 0) for k in EVENT_TYPES},
        "events_total": sum(events.values()),
        "zero_event_articles": sum(n == 0 for n in n_events),
        "multi_event_articles": sum(n >= 2 for n in n_events),
        "events_per_article": _percentiles(n_events),
        "content_chars": _percentiles([len(articles[i].clean_content) for i in members]),
        "length_tertiles": dict(Counter(length_bin(len(articles[i].clean_content), cuts) for i in members)),
        "published_min": dates[0] if dates else None,
        "published_max": dates[-1] if dates else None,
        "by_month": dict(sorted(Counter(articles[i].published_at[:7] for i in members).items())),
    }
