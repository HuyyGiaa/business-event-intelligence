import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import Row, SparkSession
from pyspark.sql.types import (
    BinaryType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)
from se363_data_platform.streaming.bronze_contract import BRONZE_FIELD_NAMES
from se363_data_platform.streaming.bronze_stream import (
    ERROR_COLUMN,
    KAFKA_METADATA_COLUMNS,
    parse_kafka_records,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"
KAFKA_SCHEMA = StructType(
    [
        StructField("key", BinaryType(), False),
        StructField("value", BinaryType(), False),
        StructField("topic", StringType(), False),
        StructField("partition", IntegerType(), False),
        StructField("offset", LongType(), False),
        StructField("timestamp", TimestampType(), False),
    ]
)


def _message() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _kafka_row(message: dict[str, object], offset: int) -> Row:
    return Row(
        key=str(message["key"]).encode(),
        value=json.dumps(message["value"]).encode(),
        topic="news.raw",
        partition=0,
        offset=offset,
        timestamp=datetime(2026, 12, 6, tzinfo=timezone.utc),
    )


def test_parse_kafka_record_maps_valid_value_and_preserves_error_provenance(
    spark: SparkSession,
) -> None:
    valid = _message()
    invalid = copy.deepcopy(valid)
    invalid_value = copy.deepcopy(invalid["value"])
    invalid_value["raw_content"] = None
    invalid["value"] = invalid_value
    frame = spark.createDataFrame([_kafka_row(valid, 10), _kafka_row(invalid, 11)], KAFKA_SCHEMA)

    rows = parse_kafka_records(frame).orderBy("_kafka_offset").collect()

    assert tuple(rows[0].asDict()) == (
        *BRONZE_FIELD_NAMES,
        *KAFKA_METADATA_COLUMNS,
        ERROR_COLUMN,
    )
    assert rows[0].ingestion_id == "obs-live-002"
    assert rows[0].collected_at == datetime(2026, 12, 5, 3, 0)
    assert rows[0]._contract_error is None
    assert rows[1]._kafka_topic == "news.raw"
    assert rows[1]._kafka_partition == 0
    assert rows[1]._kafka_offset == 11
    assert "not valid under any of the given schemas" in rows[1]._contract_error


def test_parse_kafka_record_does_not_persist_article_id_or_kafka_key(
    spark: SparkSession,
) -> None:
    message = _message()
    frame = spark.createDataFrame([_kafka_row(message, 0)], KAFKA_SCHEMA)

    columns = parse_kafka_records(frame).columns

    assert "article_id" not in columns
    assert "key" not in columns
    assert columns[: len(BRONZE_FIELD_NAMES)] == list(BRONZE_FIELD_NAMES)
