"""Deterministic overlapping chunking that preserves original character offsets.

A chunk is a ``[start, end)`` range of the original field text; chunk text is always
``text[start:end]``, so no character is rewritten and offsets map back trivially. Chunks break
at paragraph boundaries (``\\n``) where possible. A single paragraph longer than the budget is
split at sentence ends, and as a last resort at a character position found by bisection.

``plan_chunks`` guarantees full coverage: the union of chunks equals ``[0, len(text))``. This is
checked by :func:`assert_full_coverage`, which raises instead of silently truncating.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

TokenCounter = Callable[[str], int]

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


class ChunkingError(ValueError):
    """The text cannot be covered by chunks under the given budget."""


@dataclass(frozen=True)
class TextChunk:
    """A half-open character range of a field text."""

    index: int
    start: int
    end: int

    def slice(self, text: str) -> str:
        return text[self.start : self.end]


def _units(text: str) -> list[tuple[int, int]]:
    """Paragraph units as (start, end) ranges; each unit keeps its trailing newline."""
    units: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"\n", text):
        units.append((start, match.end()))
        start = match.end()
    if start < len(text):
        units.append((start, len(text)))
    return units


def _split_long_unit(
    text: str, start: int, end: int, budget: int, count: TokenCounter
) -> list[tuple[int, int]]:
    """Split one over-budget unit into sentence pieces, then bisect pieces that still exceed."""
    cuts = [start] + [start + m.end() for m in _SENTENCE_END.finditer(text[start:end])] + [end]
    pieces = [(a, b) for a, b in zip(cuts, cuts[1:], strict=False) if b > a]
    result: list[tuple[int, int]] = []
    for a, b in pieces:
        while count(text[a:b]) > budget:
            lo, hi = a + 1, b
            while lo < hi:  # largest cut with count(text[a:cut]) <= budget
                mid = (lo + hi + 1) // 2
                if count(text[a:mid]) <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            if lo <= a:
                raise ChunkingError("budget too small for a single character")
            result.append((a, lo))
            a = lo
        result.append((a, b))
    return result


def plan_chunks(text: str, count: TokenCounter, max_tokens: int, overlap_tokens: int) -> list[TextChunk]:
    """Cover ``text`` with chunks of at most ``max_tokens`` tokens and about ``overlap_tokens`` overlap.

    Returns one chunk for text that already fits. Overlap is built from whole units taken from
    the end of the previous chunk, so the same paragraph can appear in two adjacent chunks.
    """
    if max_tokens <= 0 or overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ChunkingError("require 0 <= overlap_tokens < max_tokens")
    if not text:
        return [TextChunk(0, 0, 0)]
    if count(text) <= max_tokens:
        return [TextChunk(0, 0, len(text))]
    units: list[tuple[int, int]] = []
    for start, end in _units(text):
        if count(text[start:end]) > max_tokens:
            units.extend(_split_long_unit(text, start, end, max_tokens, count))
        else:
            units.append((start, end))
    chunks: list[TextChunk] = []
    i = 0
    while i < len(units):
        j = i
        while j + 1 < len(units) and count(text[units[i][0] : units[j + 1][1]]) <= max_tokens:
            j += 1
        chunks.append(TextChunk(len(chunks), units[i][0], units[j][1]))
        if j == len(units) - 1:
            break
        # Next chunk starts with trailing units of this chunk that fit in the overlap budget,
        # always advancing by at least one unit.
        k = j
        while k > i + 1 and count(text[units[k - 1][0] : units[j][1]]) <= overlap_tokens:
            k -= 1
        next_i = k if count(text[units[k][0] : units[j][1]]) <= overlap_tokens else j + 1
        i = max(next_i, i + 1)
    assert_full_coverage(text, chunks)
    return chunks


def assert_full_coverage(text: str, chunks: list[TextChunk]) -> None:
    """Raise :class:`ChunkingError` unless the chunks cover every character of ``text``."""
    covered = 0
    for chunk in sorted(chunks, key=lambda c: c.start):
        if chunk.start > covered:
            raise ChunkingError(f"gap in coverage at [{covered},{chunk.start})")
        covered = max(covered, chunk.end)
    if covered < len(text):
        raise ChunkingError(f"text not covered after offset {covered}")
