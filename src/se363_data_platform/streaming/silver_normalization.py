"""Pure Bronze-to-Silver canonical article normalization."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from zoneinfo import ZoneInfo

from se363_contracts.semantics import (
    article_id_for,
    canonicalize_url,
    content_hash_for,
    normalize_text,
)

VIETNAM_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
VIETNAMESE_MARKERS = frozenset(
    "ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ"
)
VIETNAMESE_WORDS = frozenset(
    {
        "bao",
        "bo",
        "cac",
        "cho",
        "co",
        "cong",
        "cua",
        "da",
        "dau",
        "doanh",
        "duoc",
        "gia",
        "giam",
        "hang",
        "hop",
        "ket",
        "kinh",
        "la",
        "loi",
        "mat",
        "moi",
        "nam",
        "nay",
        "ngan",
        "nhuan",
        "phan",
        "phat",
        "phieu",
        "qua",
        "quy",
        "ra",
        "san",
        "se",
        "tang",
        "thi",
        "thu",
        "tram",
        "trong",
        "truong",
        "tu",
        "ty",
        "va",
        "ve",
        "viet",
        "voi",
        "xuat",
    }
)
ENGLISH_WORDS = frozenset(
    {
        "a",
        "agreement",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "board",
        "by",
        "company",
        "for",
        "from",
        "has",
        "in",
        "is",
        "it",
        "joins",
        "launch",
        "new",
        "next",
        "of",
        "on",
        "product",
        "said",
        "signed",
        "the",
        "this",
        "to",
        "today",
        "was",
        "week",
        "will",
        "with",
    }
)
WORD_PATTERN = re.compile(r"[a-z]+")


class SilverNormalizationError(ValueError):
    """Raised when a valid Bronze observation cannot form a Silver article."""


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.lower() in {"script", "style"}:
            self._ignored_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


def normalize_bronze_observation(observation: Mapping[str, Any]) -> dict[str, Any]:
    """Map one Bronze observation to canonical, unversioned Silver fields."""

    ingestion_id = str(observation["ingestion_id"])
    title = normalize_text(str(observation.get("raw_title") or ""))
    if not title:
        raise SilverNormalizationError(f"{ingestion_id}: title is required for Silver")

    content = _inline_content(observation)
    if not content:
        raise SilverNormalizationError(
            f"{ingestion_id}: inline content is required; raw_object_uri resolution is unavailable"
        )

    source = str(observation["source"]).strip().lower()
    canonical_url = canonicalize_url(str(observation["original_url"]))
    published_at = publication_timestamp(observation.get("published_at_raw"))
    collected_at = _required_utc_timestamp(observation["collected_at"])
    language = _detect_language(f"{title}\n{content}")
    return {
        "ingestion_id": ingestion_id,
        "article_id": article_id_for(source, canonical_url),
        "source": source,
        "canonical_url": canonical_url,
        "title": title,
        "clean_content": content,
        "published_at": published_at,
        "collected_at": collected_at,
        "language": language,
        "author": None,
        "content_hash": content_hash_for(title, content),
        "word_count": len(content.split()),
        "published_date": published_at.astimezone(VIETNAM_TIMEZONE).date()
        if published_at
        else None,
    }


def _inline_content(observation: Mapping[str, Any]) -> str:
    raw_content = observation.get("raw_content")
    if isinstance(raw_content, str) and raw_content.strip():
        return normalize_text(raw_content)

    raw_html = observation.get("raw_html")
    if isinstance(raw_html, str) and raw_html.strip():
        parser = _VisibleTextParser()
        parser.feed(raw_html)
        parser.close()
        return normalize_text(" ".join(parser.parts))
    return ""


def publication_timestamp(value: Any) -> datetime | None:
    """Parse a source publication timestamp using the shared Silver semantics."""

    if value is None or not str(value).strip():
        return None
    try:
        parsed = _parse_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _required_utc_timestamp(value: Any) -> datetime:
    parsed = _parse_datetime(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("collected_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return parsedate_to_datetime(text)


def _detect_language(value: str) -> str:
    folded = _fold_vietnamese(value)
    tokens = WORD_PATTERN.findall(folded)
    if len(tokens) < 6 or len(set(tokens)) < 4:
        return "und"

    vietnamese_evidence = sum(token in VIETNAMESE_WORDS for token in tokens)
    english_evidence = sum(token in ENGLISH_WORDS for token in tokens)
    diacritic_evidence = sum(character.lower() in VIETNAMESE_MARKERS for character in value)

    if english_evidence >= 4 and english_evidence > vietnamese_evidence:
        return "und"
    if vietnamese_evidence >= 4 and vietnamese_evidence >= english_evidence + 2:
        return "vi"
    if (
        diacritic_evidence >= 2
        and vietnamese_evidence >= 2
        and vietnamese_evidence >= english_evidence
    ):
        return "vi"
    return "und"


def _fold_vietnamese(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    return "".join(character for character in decomposed if not unicodedata.combining(character))
