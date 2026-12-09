import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pyspark.sql.types import StringType, TimestampType
from se363_data_platform.streaming.bronze_contract import (
    BRONZE_FIELD_NAMES,
    ContractViolation,
    bronze_schema,
    decode_news_raw_message,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"


def _message() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_valid_news_raw_decodes_exact_bronze_fields_and_utc_timestamps() -> None:
    message = _message()

    decoded = decode_news_raw_message(str(message["key"]), json.dumps(message["value"]))

    assert tuple(decoded) == BRONZE_FIELD_NAMES
    assert decoded["ingestion_id"] == "obs-live-002"
    assert decoded["collected_at"] == datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc)
    assert decoded["ingestion_timestamp"] == datetime(2026, 12, 5, 3, 0, 1, tzinfo=timezone.utc)


def test_news_raw_rejects_key_that_is_not_computed_article_identity() -> None:
    message = _message()

    with pytest.raises(ContractViolation, match="Kafka key does not match article_id"):
        decode_news_raw_message("a" * 64, json.dumps(message["value"]))


def test_news_raw_rejects_record_without_usable_payload() -> None:
    message = _message()
    value = copy.deepcopy(message["value"])
    value["raw_content"] = None

    with pytest.raises(ContractViolation, match="not valid under any of the given schemas"):
        decode_news_raw_message(str(message["key"]), json.dumps(value))


def test_news_raw_rejects_additional_bronze_field() -> None:
    message = _message()
    value = copy.deepcopy(message["value"])
    value["article_id"] = message["key"]

    with pytest.raises(ContractViolation, match="Additional properties are not allowed"):
        decode_news_raw_message(str(message["key"]), json.dumps(value))


def test_bronze_spark_schema_matches_p0_types_and_order() -> None:
    schema = bronze_schema()

    assert tuple(field.name for field in schema) == BRONZE_FIELD_NAMES
    assert isinstance(schema["source"].dataType, StringType)
    assert isinstance(schema["collected_at"].dataType, TimestampType)
    assert isinstance(schema["ingestion_timestamp"].dataType, TimestampType)
    assert schema["ingestion_id"].nullable is False
    assert schema["raw_content"].nullable is True
    assert schema["content_hash"].nullable is True
