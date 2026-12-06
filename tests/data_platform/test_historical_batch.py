import copy
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from se363_data_platform.streaming.bronze_delta import InvalidBronzeBatch
from se363_data_platform.streaming.historical_app import (
    HistoricalBatchConfig,
    HistoricalFilterError,
    read_bounded_historical_records,
)

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests/fixtures/news_raw_message.json"


def _record(**changes: object) -> dict:
    record = copy.deepcopy(json.loads(FIXTURE.read_text(encoding="utf-8"))["value"])
    record.update(changes)
    return record


def _write_jsonl(path: Path, *records: dict) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def test_historical_config_requires_bounded_input_and_distinct_paths(
    tmp_path: Path,
) -> None:
    values = {
        "input_path": str(tmp_path / "input.jsonl"),
        "bronze_path": str(tmp_path / "bronze"),
        "silver_path": str(tmp_path / "silver"),
        "checkpoint_path": str(tmp_path / "checkpoint"),
        "publication_state_path": str(tmp_path / "publication-state"),
        "max_records": 10,
    }

    HistoricalBatchConfig(**values)
    with pytest.raises(ValueError, match="max_records"):
        HistoricalBatchConfig(**{**values, "max_records": 0})
    with pytest.raises(ValueError, match="must be different"):
        HistoricalBatchConfig(**{**values, "silver_path": values["bronze_path"]})


def test_reads_valid_jsonl_with_source_date_and_deterministic_limit(
    spark, tmp_path: Path
) -> None:
    path = tmp_path / "historical.jsonl"
    _write_jsonl(
        path,
        _record(
            ingestion_id="obs-3",
            source="other",
            original_url="https://other.invalid/3",
            source_item_id="3",
        ),
        _record(ingestion_id="obs-2", collected_at="2026-12-05T03:00:00Z"),
        _record(ingestion_id="obs-1", collected_at="2026-12-05T02:00:00Z"),
    )

    selected = read_bounded_historical_records(
        spark,
        HistoricalBatchConfig(
            input_path=str(path),
            source="synthetic",
            published_from=date(2026, 12, 5),
            published_to=date(2026, 12, 5),
            max_records=1,
            bronze_path=str(tmp_path / "bronze"),
            silver_path=str(tmp_path / "silver"),
            checkpoint_path=str(tmp_path / "checkpoint"),
            publication_state_path=str(tmp_path / "publication-state"),
        ),
    )

    assert [row.ingestion_id for row in selected.collect()] == ["obs-1"]


def test_invalid_record_fails_before_filtering(spark, tmp_path: Path) -> None:
    path = tmp_path / "invalid.jsonl"
    path.write_text('{"source":"filtered-out"}\n', encoding="utf-8")
    config = HistoricalBatchConfig(
        input_path=str(path),
        source="synthetic",
        max_records=10,
        bronze_path=str(tmp_path / "bronze"),
        silver_path=str(tmp_path / "silver"),
        checkpoint_path=str(tmp_path / "checkpoint"),
        publication_state_path=str(tmp_path / "publication-state"),
    )

    with pytest.raises(InvalidBronzeBatch, match="invalid historical input"):
        read_bounded_historical_records(spark, config)


@pytest.mark.parametrize("published_at_raw", [None, "not-a-timestamp"])
def test_date_filter_rejects_missing_or_invalid_publication_time(
    spark, tmp_path: Path, published_at_raw: str | None
) -> None:
    path = tmp_path / "missing-date.jsonl"
    _write_jsonl(path, _record(published_at_raw=published_at_raw))
    config = HistoricalBatchConfig(
        input_path=str(path),
        published_from=date(2026, 12, 1),
        max_records=10,
        bronze_path=str(tmp_path / "bronze"),
        silver_path=str(tmp_path / "silver"),
        checkpoint_path=str(tmp_path / "checkpoint"),
        publication_state_path=str(tmp_path / "publication-state"),
    )

    with pytest.raises(HistoricalFilterError, match="published_at_raw"):
        read_bounded_historical_records(spark, config)


def test_historical_entrypoint_is_directly_executable() -> None:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "src/se363_data_platform/streaming/historical_app.py"),
            "--help",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "--input" in result.stdout
    assert "--source" in result.stdout
    assert "--published-from" in result.stdout
    assert "--published-to" in result.stdout
    assert "--max-records" in result.stdout
    assert "--execution-mode" in result.stdout
