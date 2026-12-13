"""End-to-end deterministic merge behavior over an object-store boundary."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from se363_collectors.historical.manifest import ObjectRef, ShardManifest
from se363_collectors.historical.merge import (
    IntegrityError,
    MergeConflict,
    merge_completed_shards,
)


class MemoryObjectStore:
    """Specific in-memory substitute for the external S3 byte boundary."""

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


def _record(ingestion_id: str, **changes: object) -> dict[str, object]:
    value = json.loads(Path("tests/fixtures/bronze_historical.json").read_text())
    value.update(
        {
            "ingestion_id": ingestion_id,
            "source": "worldbank",
            "original_url": "https://www.worldbank.org/en/news/press-release/example",
        }
    )
    value.update(changes)
    return value


def _payload(*records: dict[str, object]) -> bytes:
    return b"".join(
        (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode()
        for record in records
    )


def _manifest(source: str, run_id: str, key: str, payload: bytes, records: int) -> ShardManifest:
    return ShardManifest(
        run_id=run_id,
        source=source,
        historical_cutoff="2026-12-13T00:00:00+07:00",
        date_from="2024-01-01",
        date_to="2026-12-12",
        objects=(ObjectRef.from_bytes(key, payload, records),),
        collector_version="0.2.0",
        schema_version="1.0.0",
        rights_reference=f"registry:{source}",
    )


def test_merge_fails_before_output_when_input_checksum_differs() -> None:
    """Catch a COMPLETE manifest being trusted without object integrity verification."""

    store = MemoryObjectStore()
    key = "landing/worldbank/run-001/part-00001.jsonl"
    original = _payload(_record("obs-001"))
    store.objects[key] = original.replace(b"synthetic", b"synxhetic", 1)
    manifest = _manifest("worldbank", "run-001", key, original, 1)

    with pytest.raises(IntegrityError, match="checksum"):
        merge_completed_shards(store, (manifest,), batch_id="batch-001")
    assert store.list_prefix("merged/batch-001/") == ()


def test_merge_rejects_conflicting_duplicate_ingestion_identity() -> None:
    """Catch deterministic deduplication from hiding two different observation payloads."""

    store = MemoryObjectStore()
    key_a = "landing/worldbank/run-a/part-00001.jsonl"
    key_b = "landing/worldbank/run-b/part-00001.jsonl"
    first = _payload(_record("obs-001"))
    changed = deepcopy(_record("obs-001"))
    changed["raw_title"] = "Conflicting title"
    second = _payload(changed)
    store.objects.update({key_a: first, key_b: second})

    with pytest.raises(MergeConflict, match="obs-001"):
        merge_completed_shards(
            store,
            (
                _manifest("worldbank", "run-a", key_a, first, 1),
                _manifest("worldbank", "run-b", key_b, second, 1),
            ),
            batch_id="batch-conflict",
        )


def test_merge_is_byte_idempotent_and_reports_invalid_cutoff_and_duplicate_rows() -> None:
    """Catch nondeterministic output, permissive cutoff handling or duplicate inflation."""

    store = MemoryObjectStore()
    key = "landing/worldbank/run-001/part-00001.jsonl"
    valid = _record("obs-001")
    after_cutoff = _record("obs-late", published_at_raw="2026-12-13T00:00:00+07:00")
    input_bytes = _payload(valid, valid, after_cutoff) + b'{"not":"bronze"}\n'
    store.objects[key] = input_bytes
    manifest = _manifest("worldbank", "run-001", key, input_bytes, 4)

    first = merge_completed_shards(store, (manifest,), batch_id="batch-001")
    before = dict(store.objects)
    second = merge_completed_shards(store, (manifest,), batch_id="batch-001")

    assert second == first
    assert store.objects == before
    assert first.input_records == 4
    assert first.valid_records == 1
    assert first.duplicate_records == 1
    assert first.rejected_records == 2
    merged = store.objects["merged/batch-001/articles.jsonl"]
    assert [json.loads(line) for line in merged.splitlines()] == [valid]
    rejected = [json.loads(line) for line in store.objects["merged/batch-001/rejected.jsonl"].splitlines()]
    assert {item["reason"] for item in rejected} == {
        "published_at is not before historical_cutoff",
        "Bronze contract validation failed",
    }


def test_merge_fails_closed_on_manifest_source_or_rights_scope_mismatch() -> None:
    store = MemoryObjectStore()
    key = "landing/worldbank/run-001/part-00001.jsonl"
    wrong_source = _payload(_record("obs-001", source="cafef"))
    store.objects[key] = wrong_source

    with pytest.raises(IntegrityError, match="source or provenance"):
        merge_completed_shards(
            store,
            (_manifest("worldbank", "run-001", key, wrong_source, 1),),
            batch_id="batch-source-mismatch",
        )

    valid = _payload(_record("obs-002"))
    store.objects[key] = valid
    manifest = _manifest("worldbank", "run-001", key, valid, 1)
    invalid_rights = ShardManifest(
        **{**manifest.__dict__, "rights_reference": "registry:cafef"}
    )
    with pytest.raises(IntegrityError, match="rights reference"):
        merge_completed_shards(
            store, (invalid_rights,), batch_id="batch-rights-mismatch"
        )
