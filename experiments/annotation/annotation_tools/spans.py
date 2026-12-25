"""Deterministic evidence-span resolution and checking.

Offsets are zero-based Unicode code-point offsets, half-open ``[start, end)``, into either
``title`` or ``clean_content`` of the original Silver row (no normalisation). A quoted span
that occurs more than once must name its occurrence explicitly; the resolver never silently
picks the first match. A quote that cannot be found raises ``SpanError`` instead of
inventing offsets.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

FIELDS = ("title", "clean_content")


class SpanError(ValueError):
    """A span cannot be grounded exactly in the source text."""


def occurrences(haystack: str, needle: str) -> list[int]:
    """All start offsets of ``needle`` in ``haystack``, overlapping matches included."""

    starts, index = [], haystack.find(needle)
    while index != -1:
        starts.append(index)
        index = haystack.find(needle, index + 1)
    return starts


def resolve(article: Mapping[str, Any], field: str, text: str, occurrence: int | None = None) -> dict:
    """Return ``{field, start, end, text}`` for an exact quote.

    ``occurrence`` is 1-based and required when ``text`` appears more than once.
    """

    if field not in FIELDS:
        raise SpanError(f"unknown field {field!r}")
    if not text:
        raise SpanError("empty quote")
    starts = occurrences(article[field], text)
    if not starts:
        raise SpanError(f"quote not found in {field}: {text[:60]!r}")
    if occurrence is None:
        if len(starts) > 1:
            raise SpanError(
                f"quote occurs {len(starts)} times in {field}; occurrence required: {text[:60]!r}"
            )
        occurrence = 1
    if not 1 <= occurrence <= len(starts):
        raise SpanError(f"occurrence {occurrence} out of range 1..{len(starts)} for {text[:60]!r}")
    start = starts[occurrence - 1]
    return {"field": field, "start": start, "end": start + len(text), "text": text}


def check(article: Mapping[str, Any], span: Mapping[str, Any]) -> str | None:
    """Return an error message if ``span`` is not exactly grounded, else ``None``."""

    field = span.get("field")
    if field not in FIELDS:
        return f"unknown field {field!r}"
    source = article[field]
    start, end = span.get("start"), span.get("end")
    if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(source)):
        return f"offsets out of range [{start},{end}) for {field} of length {len(source)}"
    if source[start:end] != span.get("text"):
        return f"text mismatch at {field}[{start}:{end}]: {source[start:end]!r} != {span.get('text')!r}"
    return None
