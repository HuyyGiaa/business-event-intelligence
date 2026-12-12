"""Behavioral tests for the bounded SeaweedFS Delta acceptance harness."""

from __future__ import annotations

import pytest

from se363_data_platform.streaming.s3_delta_acceptance import (
    DeltaAcceptanceConfig,
    snapshot_summary,
)


def test_config_rejects_paths_outside_acceptance_prefix() -> None:
    """Catch a missing safety guard that could overwrite production table prefixes."""

    with pytest.raises(ValueError, match="acceptance/phase2"):
        DeltaAcceptanceConfig(
            run_id="run-001",
            endpoint="http://seaweedfs-all-in-one.se363-storage:8333",
            table_path="s3a://se363-lakehouse/bronze/news_articles",
            evidence_path="s3a://se363-lakehouse/acceptance/phase2/run-001/result.json",
        )


def test_config_requires_internal_http_endpoint_and_matching_run_prefix() -> None:
    """Catch accidental external/TLS endpoints or evidence written under another run."""

    with pytest.raises(ValueError, match="internal HTTP"):
        DeltaAcceptanceConfig(
            run_id="run-001",
            endpoint="https://s3.example.com",
            table_path="s3a://se363-lakehouse/acceptance/phase2/run-001/delta",
            evidence_path="s3a://se363-lakehouse/acceptance/phase2/run-001/result.json",
        )

    with pytest.raises(ValueError, match="run_id"):
        DeltaAcceptanceConfig(
            run_id="run-001",
            endpoint="http://seaweedfs-all-in-one.se363-storage:8333",
            table_path="s3a://se363-lakehouse/acceptance/phase2/run-001/delta",
            evidence_path="s3a://se363-lakehouse/acceptance/phase2/run-002/result.json",
        )


def test_snapshot_summary_is_order_independent_and_detects_payload_changes() -> None:
    """Catch summaries that vary by Spark row order or ignore committed payload changes."""

    rows = [
        {"id": "b", "value": "second", "version": 2},
        {"id": "a", "value": "first", "version": 1},
    ]
    expected = {
        "count": 2,
        "sha256": "c007e142bb9116b423d129d97a981a9ed02473510b828232fd12afabfe3e593e",
    }

    assert snapshot_summary(rows, key_fields=("id", "version")) == expected
    assert snapshot_summary(list(reversed(rows)), key_fields=("id", "version")) == expected
    assert snapshot_summary(
        [{"id": "a", "value": "changed", "version": 1}],
        key_fields=("id", "version"),
    ) != expected
