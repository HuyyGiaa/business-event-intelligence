"""Bounded campaign behavior for durable JSONL landing and checkpoint state."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from se363_collectors.historical.campaign import (
    CampaignConfig,
    campaign_task_from_index,
    commit_jsonl_shard,
    load_checkpoint,
    save_checkpoint,
    validate_task_count,
)


class MemoryObjectStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None:
        if if_absent and key in self.objects and self.objects[key] != value:
            raise FileExistsError(key)
        self.objects[key] = value

    def exists(self, key: str) -> bool:
        return key in self.objects

    def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(sorted(key for key in self.objects if key.startswith(prefix)))


def _worldbank_jsonl(**changes: object) -> bytes:
    record = json.loads(Path("tests/fixtures/bronze_historical.json").read_text())
    record.update(
        {
            "source": "worldbank",
            "original_url": "https://www.worldbank.org/vi/news/press-release/example",
            **changes,
        }
    )
    return (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode()


def _config(**changes: object) -> CampaignConfig:
    values = {
        "source": "worldbank",
        "run_id": "worldbank-pilot-001",
        "date_from": "2024-01-01",
        "date_to": "2026-12-12",
        "historical_cutoff": "2026-12-13T00:00:00+07:00",
        "collector_version": "0.2.0",
    }
    values.update(changes)
    return CampaignConfig(**values)


def test_commit_validates_then_publishes_manifest_and_resumes_idempotently() -> None:
    """Catch a manifest published before verified data or a rerun that mutates objects."""

    store = MemoryObjectStore()
    payload = _worldbank_jsonl()

    first = commit_jsonl_shard(store, _config(), payload, part_number=1)
    before = dict(store.objects)
    second = commit_jsonl_shard(store, _config(), payload, part_number=1)

    assert second == first
    assert store.objects == before
    assert store.get_bytes("landing/worldbank/worldbank-pilot-001/part-00001.jsonl") == payload
    assert first.objects[0].records == 1
    checkpoint = load_checkpoint(store, "worldbank", "worldbank-pilot-001")
    assert checkpoint == {
        "completed_parts": ["part-00001.jsonl"],
        "historical_cutoff": "2026-12-13T00:00:00+07:00",
        "manifest_key": "landing/worldbank/worldbank-pilot-001/manifest.json",
        "run_id": "worldbank-pilot-001",
        "source": "worldbank",
        "status": "COMPLETE",
    }


def test_cutoff_or_unapproved_source_fails_before_any_object_write() -> None:
    """Catch unauthorized or non-historical body data entering landing storage."""

    store = MemoryObjectStore()
    late = _worldbank_jsonl(published_at_raw="2026-12-13T00:00:00+07:00")
    with pytest.raises(ValueError, match="historical_cutoff"):
        commit_jsonl_shard(store, _config(), late, part_number=1)
    with pytest.raises(PermissionError, match="vietstock"):
        commit_jsonl_shard(
            store,
            _config(source="vietstock", run_id="vietstock-001"),
            _worldbank_jsonl(source="vietstock"),
            part_number=1,
        )
    assert store.objects == {}


def test_campaign_rejects_out_of_range_or_out_of_scope_fulltext() -> None:
    store = MemoryObjectStore()

    with pytest.raises(ValueError, match="date range"):
        commit_jsonl_shard(
            store,
            _config(),
            _worldbank_jsonl(published_at_raw="2023-12-31T23:59:59+07:00"),
            part_number=1,
        )
    with pytest.raises(ValueError, match="provenance"):
        commit_jsonl_shard(
            store,
            _config(),
            _worldbank_jsonl(original_url="https://example.test/news/press-release/copied"),
            part_number=1,
        )
    with pytest.raises(ValueError, match="provenance"):
        commit_jsonl_shard(
            store,
            _config(),
            _worldbank_jsonl(
                original_url="https://www.worldbank.org/en/news/press-release/english"
            ),
            part_number=1,
        )

    assert store.objects == {}


def test_checkpoint_keys_are_source_and_run_scoped() -> None:
    """Catch one adapter overwriting another adapter's recovery cursor."""

    store = MemoryObjectStore()
    save_checkpoint(store, "worldbank", "run-a", {"cursor": "page-2"})
    save_checkpoint(store, "voa", "run-a", {"cursor": "page-9"})

    assert load_checkpoint(store, "worldbank", "run-a") == {"cursor": "page-2"}
    assert load_checkpoint(store, "voa", "run-a") == {"cursor": "page-9"}


def test_indexed_campaign_has_fixed_mapping_and_global_five_task_cap() -> None:
    """Catch index drift or a launcher accepting more than five concurrent tasks."""

    tasks = ({"source": "worldbank", "run_id": "one"}, {"source": "voa", "run_id": "two"})
    assert validate_task_count(tasks) == 2
    assert campaign_task_from_index(tasks, 1) == {"source": "voa", "run_id": "two"}
    with pytest.raises(ValueError, match="maximum is 5"):
        validate_task_count(tuple({"source": "synthetic", "run_id": str(i)} for i in range(6)))
    with pytest.raises(IndexError, match="task index"):
        campaign_task_from_index(tasks, 2)
    with pytest.raises(ValueError, match="duplicate source/run/date range"):
        validate_task_count((tasks[0], dict(tasks[0])))
