import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from se363_data_platform.streaming.bronze_contract import (
    BRONZE_FIELD_NAMES,
    bronze_schema,
    decode_news_raw_message,
)
from se363_data_platform.streaming.bronze_delta import (
    IngestionConflict,
    InvalidBronzeBatch,
    merge_bronze_batch,
)
from se363_data_platform.streaming.bronze_stream import ERROR_COLUMN

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"


def _record() -> dict[str, object]:
    message = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return decode_news_raw_message(str(message["key"]), json.dumps(message["value"]))


def _batch(spark: SparkSession, records: list[dict[str, object]]):
    return (
        spark.createDataFrame(records, bronze_schema())
        .withColumn("_kafka_topic", F.lit("news.raw"))
        .withColumn("_kafka_partition", F.lit(0))
        .withColumn("_kafka_offset", F.monotonically_increasing_id())
        .withColumn(ERROR_COLUMN, F.lit(None).cast("string"))
    )


def test_merge_is_idempotent_for_physical_duplicates_and_replay(
    spark: SparkSession, tmp_path: Path
) -> None:
    record = _record()
    path = str(tmp_path / "bronze")

    merge_bronze_batch(_batch(spark, [record, record]), batch_id=0, table_path=path)
    merge_bronze_batch(_batch(spark, [record]), batch_id=0, table_path=path)

    rows = spark.read.format("delta").load(path).collect()
    assert len(rows) == 1
    assert rows[0].ingestion_id == "obs-live-002"


def test_merge_preserves_distinct_observations_of_same_article(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _record()
    revision = copy.deepcopy(first)
    revision["ingestion_id"] = "obs-live-003"
    revision["raw_content"] = "Nội dung synthetic revision."
    revision["content_hash"] = "d" * 64
    revision["collected_at"] = datetime(2026, 12, 5, 4, 0, tzinfo=timezone.utc)
    revision["ingestion_timestamp"] = datetime(2026, 12, 5, 4, 0, 1, tzinfo=timezone.utc)
    path = str(tmp_path / "bronze")

    merge_bronze_batch(_batch(spark, [first]), batch_id=0, table_path=path)
    merge_bronze_batch(_batch(spark, [revision]), batch_id=1, table_path=path)

    rows = spark.read.format("delta").load(path).orderBy("ingestion_id").collect()
    assert [row.ingestion_id for row in rows] == ["obs-live-002", "obs-live-003"]
    assert [row.content_hash for row in rows] == ["c" * 64, "d" * 64]


def test_merge_rejects_conflicting_payload_for_existing_ingestion_id(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _record()
    conflict = copy.deepcopy(first)
    conflict["raw_content"] = "Conflicting payload with reused ingestion ID."
    conflict["content_hash"] = "e" * 64
    path = str(tmp_path / "bronze")
    merge_bronze_batch(_batch(spark, [first]), batch_id=0, table_path=path)

    with pytest.raises(IngestionConflict, match="obs-live-002"):
        merge_bronze_batch(_batch(spark, [conflict]), batch_id=1, table_path=path)

    assert spark.read.format("delta").load(path).count() == 1


def test_invalid_batch_fails_with_kafka_evidence_before_delta_commit(
    spark: SparkSession, tmp_path: Path
) -> None:
    frame = _batch(spark, [_record()]).withColumn(
        ERROR_COLUMN, F.lit("raw_content/raw_html/raw_object_uri missing")
    )
    path = tmp_path / "bronze"

    with pytest.raises(
        InvalidBronzeBatch,
        match=r"batch_id=7.*news.raw:0@0.*raw_content/raw_html/raw_object_uri missing",
    ):
        merge_bronze_batch(frame, batch_id=7, table_path=str(path))

    assert not (path / "_delta_log").exists()


def test_delta_table_contains_only_p0_bronze_columns(spark: SparkSession, tmp_path: Path) -> None:
    path = str(tmp_path / "bronze")
    merge_bronze_batch(_batch(spark, [_record()]), batch_id=0, table_path=path)

    table = spark.read.format("delta").load(path)

    assert tuple(table.columns) == BRONZE_FIELD_NAMES
    assert table.schema["ingestion_id"].nullable is False
    assert table.schema["source"].nullable is False
    assert table.schema["collected_at"].nullable is False
    assert table.schema["raw_content"].nullable is True
    assert table.schema["content_hash"].nullable is True
