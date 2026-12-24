"""Leakage groups from reviewed pair decisions (union-find over confirmed relations)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

# Relations that must stay in the same split. "related_distinct", "unrelated" and "uncertain"
# do not link articles; uncertain pairs are reported separately.
LINKING_RELATIONS: frozenset[str] = frozenset({"exact_duplicate", "near_duplicate", "same_event"})
ALL_RELATIONS: frozenset[str] = LINKING_RELATIONS | {"related_distinct", "unrelated", "uncertain"}


class DecisionError(ValueError):
    """A review decision is malformed or refers to unknown articles."""


@dataclass(frozen=True)
class ReviewDecision:
    article_a: str
    article_b: str
    relation: str
    rationale: str

    @classmethod
    def from_dict(cls, row: Mapping[str, object]) -> ReviewDecision:
        a, b = sorted((str(row["article_a"]), str(row["article_b"])))
        relation = str(row["relation"])
        if relation not in ALL_RELATIONS:
            raise DecisionError(f"unknown relation {relation!r}")
        if a == b:
            raise DecisionError("a decision must link two different articles")
        return cls(a, b, relation, str(row.get("rationale", row.get("note", ""))))


class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self.parent = {i: i for i in items}

    def find(self, item: str) -> str:
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Deterministic: the lexicographically smaller root wins.
            low, high = sorted((ra, rb))
            self.parent[high] = low


def build_groups(article_ids: Iterable[str], decisions: Iterable[ReviewDecision]) -> dict[str, list[str]]:
    """Return ``{group_id: sorted member ids}`` covering every article exactly once.

    Singleton groups are included. ``group_id`` is ``g-`` plus the first 12 characters of the
    smallest member id, so it is stable under re-runs.
    """
    ids = sorted(set(article_ids))
    known = set(ids)
    finder = _UnionFind(ids)
    for decision in decisions:
        if decision.article_a not in known or decision.article_b not in known:
            raise DecisionError(f"decision refers to unknown article: {decision}")
        if decision.relation in LINKING_RELATIONS:
            finder.union(decision.article_a, decision.article_b)
    members: dict[str, list[str]] = {}
    for article_id in ids:
        members.setdefault(finder.find(article_id), []).append(article_id)
    return {f"g-{sorted(m)[0][:12]}": sorted(m) for m in members.values()}
