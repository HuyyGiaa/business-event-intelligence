"""Sliding windows over a word sequence for encoders with a fixed maximum length, and merging of per-word
predictions back to one sequence. Every word is covered; a word longer than the budget is an error (no
truncation)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


class WindowError(ValueError):
    pass


@dataclass(frozen=True)
class Window:
    start: int  # first word index
    end: int  # one past the last word index

    def __len__(self) -> int:
        return self.end - self.start


def plan_windows(costs: Sequence[int], budget: int, overlap: int, max_items: int | None = None) -> list[Window]:
    """Greedy windows with ``sum(costs) <= budget`` (and at most ``max_items`` words); consecutive windows
    share ``overlap`` words when possible. ``costs`` are subword counts per word (special tokens excluded)."""
    if budget <= 0:
        raise WindowError("budget must be positive")
    for i, c in enumerate(costs):
        if c > budget:
            raise WindowError(f"word {i} needs {c} subwords, more than the window budget {budget}")
        if c < 1:
            raise WindowError(f"word {i} has no subword")
    n = len(costs)
    if n == 0:
        return []
    windows: list[Window] = []
    start = 0
    while True:
        total, end = 0, start
        while end < n and total + costs[end] <= budget and (max_items is None or end - start < max_items):
            total += costs[end]
            end += 1
        windows.append(Window(start, end))
        if end == n:
            break
        start = max(end - overlap, start + 1)
    return windows


def owner_windows(windows: Sequence[Window], n: int) -> list[int]:
    """For each word, the window in which it has the most context on both sides (ties: the earlier window)."""
    owner = [-1] * n
    best = [-1] * n
    for k, w in enumerate(windows):
        for i in range(w.start, w.end):
            context = min(i - w.start, w.end - 1 - i)
            if context > best[i]:
                best[i], owner[i] = context, k
    if any(o < 0 for o in owner):
        raise WindowError("some words are covered by no window")
    return owner


def merge_window_tags(windows: Sequence[Window], window_tags: Sequence[Sequence[str]], n: int) -> list[str]:
    """Per-word tags from the owning window of each word."""
    for w, tags in zip(windows, window_tags, strict=True):
        if len(tags) != len(w):
            raise WindowError("window tag count differs from window length")
    owner = owner_windows(windows, n)
    return [window_tags[owner[i]][i - windows[owner[i]].start] for i in range(n)]
