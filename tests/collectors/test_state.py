import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from se363_collectors.state import JsonStateStore, StateError

COLLECTED_AT = datetime(2026, 12, 6, 1, 2, 3, tzinfo=UTC)


def test_metadata_discovery_advances_cursor_without_marking_content_processed(
    tmp_path: Path,
) -> None:
    store = JsonStateStore(tmp_path / "state.json")

    store.record_discovery(
        source="vnexpress",
        category="kinh-doanh",
        article_id="article-a",
        published_at="2026-12-05T03:30:00Z",
    )

    assert store.cursor("vnexpress", "kinh-doanh") == {
        "published_at": "2026-12-05T03:30:00Z",
        "article_id": "article-a",
    }
    assert (
        store.observation_status("vnexpress", "kinh-doanh", "article-a", "hash-v1")
        is None
    )


def test_retry_reuses_pending_ingestion_id_and_commit_is_idempotent(
    tmp_path: Path,
) -> None:
    store = JsonStateStore(tmp_path / "state.json")

    first = store.reserve_observation(
        "cafef", "doanh-nghiep", "article-a", "hash-v1", COLLECTED_AT
    )
    retried = store.reserve_observation(
        "cafef", "doanh-nghiep", "article-a", "hash-v1", COLLECTED_AT
    )
    store.commit_observation("cafef", "doanh-nghiep", "article-a", "hash-v1")
    store.commit_observation("cafef", "doanh-nghiep", "article-a", "hash-v1")

    assert retried.ingestion_id == first.ingestion_id
    assert retried.status == "PENDING"
    assert store.observation_status(
        "cafef", "doanh-nghiep", "article-a", "hash-v1"
    ) == ("COMMITTED")


def test_content_revision_reserves_a_new_observation(tmp_path: Path) -> None:
    store = JsonStateStore(tmp_path / "state.json")

    v1 = store.reserve_observation(
        "tuoitre", "kinh-doanh", "article-a", "hash-v1", COLLECTED_AT
    )
    v2 = store.reserve_observation(
        "tuoitre", "kinh-doanh", "article-a", "hash-v2", COLLECTED_AT
    )

    assert v1.ingestion_id != v2.ingestion_id


def test_discovery_observation_and_news_raw_publication_are_independent(
    tmp_path: Path,
) -> None:
    store = JsonStateStore(tmp_path / "state.json")
    store.record_discovery(
        "vnexpress", "kinh-doanh", "article-a", "2026-12-05T03:30:00Z"
    )
    store.reserve_observation(
        "vnexpress", "kinh-doanh", "article-a", "hash-v1", COLLECTED_AT
    )
    store.commit_observation("vnexpress", "kinh-doanh", "article-a", "hash-v1")

    assert store.was_discovered("vnexpress", "kinh-doanh", "article-a")
    assert store.observation_status(
        "vnexpress", "kinh-doanh", "article-a", "hash-v1"
    ) == ("COMMITTED")
    assert (
        store.publication_status(
            "vnexpress", "kinh-doanh", "article-a", "hash-v1", "news.raw"
        )
        is None
    )

    store.acknowledge_publication(
        "vnexpress", "kinh-doanh", "article-a", "hash-v1", "news.raw"
    )
    store.acknowledge_publication(
        "vnexpress", "kinh-doanh", "article-a", "hash-v1", "news.raw"
    )

    assert store.publication_status(
        "vnexpress", "kinh-doanh", "article-a", "hash-v1", "news.raw"
    ) == ("ACKNOWLEDGED")


def test_atomic_state_write_leaves_valid_json_and_no_temp_file(tmp_path: Path) -> None:
    state_path = tmp_path / "nested" / "state.json"
    store = JsonStateStore(state_path)

    store.record_discovery(
        "vnexpress", "kinh-doanh", "article-a", "2026-12-05T03:30:00Z"
    )

    assert json.loads(state_path.read_text(encoding="utf-8"))["version"] == 1
    assert list(state_path.parent.glob(".state.json.*.tmp")) == []


def test_corrupt_state_is_reported_instead_of_silently_reset(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text("not-json", encoding="utf-8")

    with pytest.raises(StateError, match="invalid JSON state"):
        JsonStateStore(state_path)
