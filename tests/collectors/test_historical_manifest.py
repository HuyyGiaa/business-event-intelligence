"""Manifest contract tests for immutable historical shards and batches."""

from __future__ import annotations

import pytest

from se363_collectors.historical.manifest import ObjectRef, ShardManifest


def test_shard_manifest_roundtrip_preserves_commit_evidence() -> None:
    """Catch serialization that drops the checksum, cutoff or rights reference."""

    payload = b'{"record":"one"}\n'
    manifest = ShardManifest(
        run_id="worldbank-001",
        source="worldbank",
        historical_cutoff="2026-12-13T00:00:00+07:00",
        date_from="2024-01-01",
        date_to="2026-12-12",
        objects=(ObjectRef.from_bytes("landing/worldbank/worldbank-001/part-00001.jsonl", payload, 1),),
        collector_version="0.2.0",
        schema_version="1.0.0",
        rights_reference="registry:worldbank",
    )

    assert ShardManifest.from_json(manifest.to_json()) == manifest
    assert manifest.status == "COMPLETE"


def test_shard_manifest_rejects_noncomplete_status() -> None:
    """Catch mergeable manifests being created before their objects are committed."""

    payload = (
        '{"collector_version":"0.2.0","date_from":"2024-01-01",'
        '"date_to":"2026-12-12","historical_cutoff":"2026-12-13T00:00:00+07:00",'
        '"objects":[],"rights_reference":"registry:worldbank","run_id":"run-001",'
        '"schema_version":"1.0.0","source":"worldbank","status":"WRITING"}'
    )
    with pytest.raises(ValueError, match="COMPLETE"):
        ShardManifest.from_json(payload)


def test_shard_manifest_rejects_invalid_or_reversed_date_bounds() -> None:
    reference = ObjectRef.from_bytes(
        "landing/worldbank/run-001/part-00001.jsonl", b"{}\n", 1
    )
    with pytest.raises(ValueError, match="date_from"):
        ShardManifest(
            run_id="run-001",
            source="worldbank",
            historical_cutoff="2026-12-13T00:00:00+07:00",
            date_from="not-a-date",
            date_to="2026-12-12",
            objects=(reference,),
            collector_version="0.2.0",
            schema_version="1.0.0",
            rights_reference="registry:worldbank",
        )
    with pytest.raises(ValueError, match="after date_to"):
        ShardManifest(
            run_id="run-001",
            source="worldbank",
            historical_cutoff="2026-12-13T00:00:00+07:00",
            date_from="2026-12-12",
            date_to="2024-01-01",
            objects=(reference,),
            collector_version="0.2.0",
            schema_version="1.0.0",
            rights_reference="registry:worldbank",
        )
