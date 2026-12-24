"""Synthetic tests for the deterministic stratified pilot selection."""

from __future__ import annotations

from collections import Counter

from annotation_tools.selection import SOURCES, select_pilot, vn_week


def _rows() -> list[dict]:
    rows = []
    for s_index, source in enumerate(SOURCES):
        for i in range(60):
            day = 1 + (i % 28)
            rows.append({
                "article_id": f"{s_index:02d}{i:062d}", "article_version": 1,
                "content_hash": "f" * 64, "source": source,
                "published_at": f"2026-11-{day:02d}T03:00:00Z", "word_count": 200 + 37 * i,
            })
    return rows


def test_selection_is_deterministic_balanced_and_unique() -> None:
    first, second = select_pilot(_rows()), select_pilot(_rows())
    assert first == second
    assert Counter(s["source"] for s in first) == {source: 20 for source in SOURCES}
    assert len({s["article_id"] for s in first}) == 100
    assert sum(s["smoke_test"] for s in first) == 5
    for source in SOURCES:
        picked = [s for s in first if s["source"] == source]
        assert set(Counter(s["length_bin"] for s in picked).values()) <= {6, 7}
        assert len({s["published_week_vn"] for s in picked}) >= 4


def test_seed_changes_selection() -> None:
    assert select_pilot(_rows(), seed=1) != select_pilot(_rows(), seed=42)


def test_vn_week_uses_vietnam_time() -> None:
    assert vn_week("2026-12-13 18:00:00") == "2026-W51"  # Mon 14 Dec 01:00 in Vietnam
    assert vn_week("2026-12-13 16:00:00") == "2026-W50"


def test_select_batch_balances_sources_and_bins_and_skips_annotated() -> None:
    from annotation_tools.selection import SOURCES, select_batch

    selected = [{"article_id": f"{s}-{r}", "source": s, "rank_in_source": r,
                 "length_bin": ("short", "medium", "long")[r % 3]}
                for s in SOURCES for r in range(1, 21)]
    annotated = {f"{s}-1" for s in SOURCES}
    batch = select_batch(selected, annotated, size=20)
    assert len(batch) == 20 and len({a["article_id"] for a in batch}) == 20
    assert not annotated & {a["article_id"] for a in batch}
    assert Counter(a["source"] for a in batch) == dict.fromkeys(SOURCES, 4)
    assert sorted(Counter(a["length_bin"] for a in batch).values()) == [6, 7, 7]
    assert batch == select_batch(selected, annotated, size=20)
