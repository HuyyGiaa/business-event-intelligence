"""Typed data contracts for articles, entity mentions, events and annotations.

Offsets are zero-based Unicode code-point offsets, half-open ``[start, end)``, into either the
``title`` or the ``clean_content`` of the original Silver row, without any normalisation. This
matches the frozen v0.4 annotation records.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

FIELDS: tuple[str, ...] = ("title", "clean_content")
ENTITY_LABELS: tuple[str, ...] = ("COMPANY", "PERSON", "LOCATION", "MONEY")
EVENT_TYPES: tuple[str, ...] = (
    "earnings",
    "business_deal",
    "legal_regulatory",
    "product_operations",
    "corporate_change",
    "other",
)


class ContractError(ValueError):
    """A record does not satisfy the data contract."""


@dataclass(frozen=True)
class Article:
    """One Silver article; only the fields the NLP tasks need."""

    article_id: str
    source: str
    title: str
    clean_content: str
    published_at: str

    def text(self, field_name: str) -> str:
        """Return the text of ``title`` or ``clean_content``."""
        if field_name not in FIELDS:
            raise ContractError(f"unknown field {field_name!r}")
        return self.title if field_name == "title" else self.clean_content

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Article:
        try:
            return cls(
                article_id=str(row["article_id"]),
                source=str(row["source"]),
                title=str(row["title"]),
                clean_content=str(row["clean_content"]),
                published_at=str(row.get("published_at") or ""),
            )
        except KeyError as exc:
            raise ContractError(f"article row misses field {exc}") from exc


@dataclass(frozen=True, order=True)
class EntityMention:
    """A labelled entity span grounded in one article field."""

    field: str
    start: int
    end: int
    label: str
    text: str

    def key(self) -> tuple[str, int, int, str]:
        """Strict-match key (field, start, end, label)."""
        return (self.field, self.start, self.end, self.label)

    def check(self, article: Article) -> str | None:
        """Return an error message if the span is not grounded exactly, else ``None``."""
        if self.field not in FIELDS:
            return f"unknown field {self.field!r}"
        if self.label not in ENTITY_LABELS:
            return f"unknown label {self.label!r}"
        source = article.text(self.field)
        if not (0 <= self.start < self.end <= len(source)):
            return f"offsets [{self.start},{self.end}) out of range for {self.field}"
        if source[self.start : self.end] != self.text:
            return f"text mismatch at {self.field}[{self.start}:{self.end}]"
        return None

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> EntityMention:
        return cls(
            field=str(value["field"]),
            start=int(value["start"]),
            end=int(value["end"]),
            label=str(value["label"]),
            text=str(value["text"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "label": self.label,
        }


@dataclass(frozen=True)
class Event:
    """A document-level event: type, participant company texts and verbatim evidence excerpts."""

    event_type: str
    participants: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Event:
        participants = value.get("participants") or []
        evidence = value.get("evidence") or []
        if isinstance(evidence, str):
            evidence = [evidence]
        return cls(
            event_type=str(value["event_type"]),
            participants=tuple(str(p) for p in participants),
            evidence=tuple(str(e) for e in evidence),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "participants": list(self.participants),
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True)
class ArticleAnnotation:
    """Reference (or predicted) annotation of one article."""

    article_id: str
    entities: tuple[EntityMention, ...] = field(default_factory=tuple)
    events: tuple[Event, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ArticleAnnotation:
        return cls(
            article_id=str(value["article_id"]),
            entities=tuple(EntityMention.from_dict(e) for e in value.get("entities") or []),
            events=tuple(Event.from_dict(e) for e in value.get("events") or []),
        )
