"""Deterministic stratified pilot selection (metadata only, no article text is read).

Per source, articles are stratified by Vietnam-time ISO publication week and a length bin
(source-internal word-count tertiles: short/medium/long). The per-source quota is allocated
to weeks proportionally to their article counts (largest remainder, ties broken by the
seeded RNG), and inside each week picks rotate over the length bin that is least
represented so far. The selected articles are then shuffled with the same RNG; rank 1 of
each source is that source's smoke-test article.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

SOURCES = ("cafef", "vnexpress", "tuoitre", "baodautu", "thoibaonganhang")
LENGTH_BINS = ("short", "medium", "long")
VN_OFFSET = timedelta(hours=7)


def vn_week(published_at: str) -> str:
    """ISO week (``YYYY-Www``) of a Silver UTC timestamp converted to Vietnam time."""

    moment = datetime.fromisoformat(published_at.replace("Z", "")) + VN_OFFSET
    year, week, _ = moment.isocalendar()
    return f"{year}-W{week:02d}"


def _tertiles(values: Sequence[int]) -> tuple[float, float]:
    ordered = sorted(values)

    def pick(q: float) -> int:
        return ordered[min(int(q * len(ordered)), len(ordered) - 1)]

    return pick(1 / 3), pick(2 / 3)


def length_bin(words: int, cuts: tuple[float, float]) -> str:
    return "short" if words < cuts[0] else "medium" if words < cuts[1] else "long"


def _allocate(sizes: Mapping[str, int], quota: int, rng: random.Random) -> dict[str, int]:
    total = sum(sizes.values())
    exact = {week: quota * size / total for week, size in sizes.items()}
    alloc = {week: min(int(value), sizes[week]) for week, value in exact.items()}
    order = sorted(sizes, key=lambda w: (-(exact[w] - int(exact[w])), rng.random()))
    while sum(alloc.values()) < min(quota, total):
        for week in order:
            if sum(alloc.values()) >= quota:
                break
            if alloc[week] < sizes[week]:
                alloc[week] += 1
    return alloc


def select_pilot(rows: Sequence[Mapping[str, Any]], per_source: int = 20, seed: int = 42) -> list[dict]:
    """Return selected article descriptors (no text) in per-source rank order."""

    rng = random.Random(seed)
    selected: list[dict] = []
    for source in SOURCES:
        pool = sorted((r for r in rows if r["source"] == source), key=lambda r: r["article_id"])
        cuts = _tertiles([r["word_count"] for r in pool])
        strata: dict[str, dict[str, list[Mapping[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for row in pool:
            strata[vn_week(row["published_at"])][length_bin(row["word_count"], cuts)].append(row)
        for week_bins in strata.values():
            for items in week_bins.values():
                rng.shuffle(items)
        sizes = {week: sum(map(len, bins.values())) for week, bins in sorted(strata.items())}
        alloc = _allocate(sizes, per_source, rng)
        bin_counts: Counter[str] = Counter()
        chosen = []
        for week in sorted(alloc):
            for _ in range(alloc[week]):
                available = [b for b in LENGTH_BINS if strata[week][b]]
                choice = min(available, key=lambda b: (bin_counts[b], LENGTH_BINS.index(b)))
                bin_counts[choice] += 1
                row = strata[week][choice].pop()
                chosen.append({
                    "article_id": row["article_id"],
                    "article_version": row["article_version"],
                    "content_hash": row["content_hash"],
                    "source": source,
                    "published_week_vn": week,
                    "length_bin": choice,
                    "word_count": row["word_count"],
                })
        rng.shuffle(chosen)
        for rank, item in enumerate(chosen, start=1):
            item["rank_in_source"] = rank
            item["smoke_test"] = rank == 1
        selected.extend(chosen)
    return selected


def coverage(selected: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]]) -> dict:
    """Per-source counts of selected weeks/length bins versus what the snapshot offers."""

    report = {}
    for source in SOURCES:
        picked = [s for s in selected if s["source"] == source]
        weeks = {vn_week(r["published_at"]) for r in rows if r["source"] == source}
        report[source] = {
            "selected": len(picked),
            "weeks_available": len(weeks),
            "weeks_selected": len({s["published_week_vn"] for s in picked}),
            "length_bins": dict(Counter(s["length_bin"] for s in picked)),
            "weeks": dict(sorted(Counter(s["published_week_vn"] for s in picked).items())),
        }
    return report


def select_batch(
    selected: Sequence[Mapping[str, Any]], annotated: set[str], size: int = 20
) -> list[dict]:
    """Next annotation batch from an existing selection manifest (metadata only, no reselection).

    Each source gets ``size // len(SOURCES)`` articles not yet annotated. Within a source the
    lowest seeded rank of every length bin is taken first; remaining slots go, source by
    source, to the length bin that is globally least represented so far (ties: short, medium,
    long). The seeded rank order of the manifest is the only tie-break, so no new RNG is used.
    """

    per_source = size // len(SOURCES)
    pools = {s: sorted((a for a in selected if a["source"] == s and a["article_id"] not in annotated),
                       key=lambda a: a["rank_in_source"]) for s in SOURCES}
    chosen: dict[str, list[dict]] = {s: [] for s in SOURCES}
    totals: Counter[str] = Counter()
    for source in SOURCES:
        for bin_name in LENGTH_BINS:
            pick = next((a for a in pools[source] if a["length_bin"] == bin_name), None)
            if pick and len(chosen[source]) < per_source:
                chosen[source].append(pick)
                pools[source].remove(pick)
                totals[bin_name] += 1
    for _round in range(per_source):
        for source in SOURCES:
            if len(chosen[source]) >= per_source or not pools[source]:
                continue
            available = {a["length_bin"] for a in pools[source]}
            bin_name = min((b for b in LENGTH_BINS if b in available),
                           key=lambda b: (totals[b], LENGTH_BINS.index(b)))
            pick = next(a for a in pools[source] if a["length_bin"] == bin_name)
            chosen[source].append(pick)
            pools[source].remove(pick)
            totals[bin_name] += 1
    return [dict(a) for s in SOURCES for a in sorted(chosen[s], key=lambda a: a["rank_in_source"])]
