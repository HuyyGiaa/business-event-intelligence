"""Typed records shared across collector modules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DiscoveredArticle:
    source: str
    category: str
    source_item_id: str | None
    url: str
    title: str | None
    summary: str | None
    published_at_raw: str | None
    published_at: datetime | None


@dataclass(frozen=True)
class ExtractedArticle:
    title: str
    content: str
    author: str | None
