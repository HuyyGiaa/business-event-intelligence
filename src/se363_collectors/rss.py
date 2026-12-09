"""RSS discovery parsing with nullable, UTC-normalized publication timestamps."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import feedparser
from dateutil import parser as date_parser
from selectolax.lexbor import LexborHTMLParser

from se363_contracts.semantics import normalize_text

from .models import DiscoveredArticle

PUBLISHER_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def parse_published_at(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = date_parser.parse(raw)
    except (OverflowError, TypeError, ValueError):
        return None
    if parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=PUBLISHER_TIMEZONE)
    return parsed.astimezone(UTC)


def parse_rss(payload: bytes, *, source: str, category: str) -> list[DiscoveredArticle]:
    feed = feedparser.parse(payload)
    articles: list[DiscoveredArticle] = []
    for entry in feed.entries:
        url = str(entry.get("link", "")).strip()
        if not url:
            continue
        published_at_raw = _optional_text(
            entry.get("published") or entry.get("updated")
        )
        articles.append(
            DiscoveredArticle(
                source=source,
                category=category,
                source_item_id=_optional_text(entry.get("id") or entry.get("guid")),
                url=url,
                title=_optional_text(entry.get("title")),
                summary=_summary_text(entry.get("summary") or entry.get("description")),
                published_at_raw=published_at_raw,
                published_at=parse_published_at(published_at_raw),
            )
        )
    return articles


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = normalize_text(str(value))
    return text or None


def _summary_text(value: object) -> str | None:
    if value is None:
        return None
    text = LexborHTMLParser(str(value)).text(separator="\n", strip=True)
    return _optional_text(text)
