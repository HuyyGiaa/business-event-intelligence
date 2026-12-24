"""Grounding of evidence excerpts in the source text, and conservative event deduplication.

Grounding locates an excerpt in ``title`` or ``clean_content``:

- ``exact``: the excerpt occurs verbatim (first occurrence is used);
- ``normalized``: it occurs after collapsing whitespace runs on both sides and NFC
  normalisation (the returned span covers the corresponding original characters);
- ``casefold``: it occurs only after additionally lower-casing both sides (models often lower-case the
  first letter of a quoted sentence). Used only when lower-casing keeps every character a single
  character, so offsets still map one-to-one; the span covers the original characters;
- ``None``: the excerpt is not in the article (paraphrased or hallucinated).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from se363_nlp_core.contracts import FIELDS, Article, Event


@dataclass(frozen=True)
class GroundedSpan:
    field: str
    start: int
    end: int
    method: str  # "exact" | "normalized" | "casefold"


def _normalized_with_map(text: str) -> tuple[str, list[int]]:
    """Whitespace-collapsed NFC text and, per output character, its original start offset."""
    out: list[str] = []
    mapping: list[int] = []
    previous_space = False
    for index, char in enumerate(text):
        normalized = unicodedata.normalize("NFC", char)
        if char.isspace():
            if previous_space:
                continue
            previous_space = True
            out.append(" ")
            mapping.append(index)
            continue
        previous_space = False
        for piece in normalized:
            out.append(piece)
            mapping.append(index)
    return "".join(out), mapping


def ground_excerpt(article: Article, excerpt: str) -> GroundedSpan | None:
    """Locate ``excerpt`` in the article (title first); see module docstring."""
    excerpt = excerpt.strip()
    if not excerpt:
        return None
    for field_name in FIELDS:
        source = article.text(field_name)
        index = source.find(excerpt)
        if index != -1:
            return GroundedSpan(field_name, index, index + len(excerpt), "exact")
    target = re.sub(r"\s+", " ", unicodedata.normalize("NFC", excerpt))
    for field_name in FIELDS:
        normalized, mapping = _normalized_with_map(article.text(field_name))
        index = normalized.find(target)
        if index != -1:
            end_index = index + len(target) - 1
            return GroundedSpan(field_name, mapping[index], mapping[end_index] + 1, "normalized")
    lowered_target = target.lower()
    if len(lowered_target) == len(target):
        for field_name in FIELDS:
            normalized, mapping = _normalized_with_map(article.text(field_name))
            lowered = normalized.lower()
            if len(lowered) != len(normalized):
                continue
            index = lowered.find(lowered_target)
            if index != -1:
                end_index = index + len(target) - 1
                return GroundedSpan(field_name, mapping[index], mapping[end_index] + 1, "casefold")
    return None


def _all_indices(haystack: str, needle: str) -> list[int]:
    out, start = [], haystack.find(needle)
    while start != -1:
        out.append(start)
        start = haystack.find(needle, start + 1)
    return out


def ground_excerpt_all(article: Article, excerpt: str) -> list[GroundedSpan]:
    """Every occurrence of ``excerpt`` in title and clean_content, using the first method of
    exact -> normalized -> casefold that finds at least one occurrence (same rules as
    :func:`ground_excerpt`, whose span is always the first element here)."""
    excerpt = excerpt.strip()
    if not excerpt:
        return []
    found = [
        GroundedSpan(f, i, i + len(excerpt), "exact")
        for f in FIELDS
        for i in _all_indices(article.text(f), excerpt)
    ]
    if found:
        return found
    target = re.sub(r"\s+", " ", unicodedata.normalize("NFC", excerpt))
    lowered_target = target.lower()
    for method in ("normalized", "casefold"):
        if method == "casefold" and len(lowered_target) != len(target):
            break
        for f in FIELDS:
            normalized, mapping = _normalized_with_map(article.text(f))
            haystack, needle = normalized, target
            if method == "casefold":
                haystack, needle = normalized.lower(), lowered_target
                if len(haystack) != len(normalized):
                    continue
            for i in _all_indices(haystack, needle):
                found.append(GroundedSpan(f, mapping[i], mapping[i + len(target) - 1] + 1, method))
        if found:
            return found
    return []


def span_overlap(a: GroundedSpan, b: GroundedSpan) -> int:
    """Number of overlapping characters of two grounded spans (0 if different fields)."""
    if a.field != b.field:
        return 0
    return max(0, min(a.end, b.end) - max(a.start, b.start))


def dedupe_events(events: Iterable[Event]) -> tuple[list[Event], int]:
    """Drop exact duplicates (same type, participant set and evidence set); keep first order.

    Conservative by design: events that differ in any evidence excerpt are kept separately,
    because the reference allows several events of the same type per article.
    """
    seen: set[tuple[str, frozenset[str], frozenset[str]]] = set()
    kept: list[Event] = []
    dropped = 0
    for event in events:
        key = (event.event_type, frozenset(event.participants), frozenset(e.strip() for e in event.evidence))
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append(event)
    return kept, dropped
