"""Integrity checks for the immutable inputs: Silver snapshot plus reference annotations.

The checks are read-only. They never repair data; they only report problems so that a caller
can refuse to continue.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, Article, ArticleAnnotation


@dataclass(frozen=True)
class DatasetExpectations:
    """Expected counts of the frozen dataset; ``None`` disables a count check."""

    articles: int | None = None
    per_source: int | None = None
    entities: int | None = None
    events: int | None = None
    snapshot_sha256: str | None = None
    annotations_sha256: str | None = None


@dataclass
class IntegrityReport:
    """Result of :func:`check_dataset`. ``passed`` is true when ``problems`` is empty."""

    counts: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "counts": self.counts, "problems": self.problems}


def _check_record(article: Article, record: ArticleAnnotation) -> list[str]:
    problems: list[str] = []
    company_texts = {e.text for e in record.entities if e.label == "COMPANY"}
    spans_by_field: dict[str, list[tuple[int, int]]] = {}
    for mention in record.entities:
        error = mention.check(article)
        if error:
            problems.append(f"{article.article_id[:8]} entity: {error}")
        spans_by_field.setdefault(mention.field, []).append((mention.start, mention.end))
    for spans in spans_by_field.values():
        spans.sort()
        if any(nxt[0] < cur[1] for cur, nxt in zip(spans, spans[1:], strict=False)):
            problems.append(f"{article.article_id[:8]} overlapping entity spans")
    for event in record.events:
        if event.event_type not in EVENT_TYPES:
            problems.append(f"{article.article_id[:8]} unknown event type {event.event_type!r}")
        if not event.evidence:
            problems.append(f"{article.article_id[:8]} event without evidence")
        for participant in event.participants:
            if participant not in company_texts:
                problems.append(
                    f"{article.article_id[:8]} participant not a COMPANY mention: {participant!r}"
                )
        for excerpt in event.evidence:
            if excerpt not in article.title and excerpt not in article.clean_content:
                problems.append(f"{article.article_id[:8]} evidence not verbatim")
    return problems


def check_dataset(
    articles: Mapping[str, Article],
    annotations: Mapping[str, ArticleAnnotation],
    expectations: DatasetExpectations,
    *,
    snapshot_sha256: str | None = None,
    annotations_sha256: str | None = None,
) -> IntegrityReport:
    """Check id coverage, per-source balance, counts, hashes and grounding of every record."""
    report = IntegrityReport()
    by_source = Counter(a.source for a in articles.values())
    entity_labels = Counter(m.label for r in annotations.values() for m in r.entities)
    event_types = Counter(e.event_type for r in annotations.values() for e in r.events)
    report.counts = {
        "articles": len(articles),
        "annotations": len(annotations),
        "articles_by_source": dict(sorted(by_source.items())),
        "entities": sum(entity_labels.values()),
        "entities_by_label": {k: entity_labels.get(k, 0) for k in ENTITY_LABELS},
        "events": sum(event_types.values()),
        "events_by_type": {k: event_types.get(k, 0) for k in EVENT_TYPES},
        "snapshot_sha256": snapshot_sha256,
        "annotations_sha256": annotations_sha256,
    }
    problems = report.problems
    if set(articles) != set(annotations):
        problems.append(
            f"article/annotation id sets differ: {len(set(articles) - set(annotations))} without annotation, "
            f"{len(set(annotations) - set(articles))} annotations without article"
        )
    exp = expectations
    if exp.articles is not None and len(articles) != exp.articles:
        problems.append(f"expected {exp.articles} articles, found {len(articles)}")
    if exp.per_source is not None:
        for source, count in by_source.items():
            if count != exp.per_source:
                problems.append(f"source {source}: expected {exp.per_source}, found {count}")
    if exp.entities is not None and report.counts["entities"] != exp.entities:
        problems.append(f"expected {exp.entities} entities, found {report.counts['entities']}")
    if exp.events is not None and report.counts["events"] != exp.events:
        problems.append(f"expected {exp.events} events, found {report.counts['events']}")
    if exp.snapshot_sha256 and snapshot_sha256 != exp.snapshot_sha256:
        problems.append("snapshot sha256 mismatch")
    if exp.annotations_sha256 and annotations_sha256 != exp.annotations_sha256:
        problems.append("annotations sha256 mismatch")
    for article_id, record in annotations.items():
        article = articles.get(article_id)
        if article is not None:
            problems.extend(_check_record(article, record))
    return report
