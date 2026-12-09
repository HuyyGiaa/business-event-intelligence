import json
from datetime import date, datetime, timezone

import pytest
from pyspark.sql.types import DateType, IntegerType, TimestampType
from se363_data_platform.streaming.silver_contract import (
    SILVER_FIELD_NAMES,
    SilverContractViolation,
    encode_news_clean_record,
    silver_schema,
    validate_news_clean_message,
)

ARTICLE_ID = "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851"
CONTENT_HASH = "4037375bcb71e1db78ef999ba17c854aba6c154866eead56b890b670ad7f5e8b"


def _record(status: str = "VALID") -> dict[str, object]:
    return {
        "article_id": ARTICLE_ID,
        "article_version": 1,
        "source": "synthetic",
        "canonical_url": "https://example.invalid/business/source-001",
        "title": "Doanh nghiệp A ký hợp đồng thử nghiệm",
        "clean_content": "Dữ liệu synthetic hợp lệ.",
        "published_at": datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
        "collected_at": datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc),
        "language": "vi",
        "author": None,
        "content_hash": CONTENT_HASH,
        "word_count": 4,
        "published_date": date(2026, 12, 5),
        "processing_status": status,
    }


def test_silver_schema_exactly_matches_p0_fields_types_and_nullability() -> None:
    schema = silver_schema()

    assert tuple(field.name for field in schema) == SILVER_FIELD_NAMES
    assert isinstance(schema["article_version"].dataType, IntegerType)
    assert isinstance(schema["published_at"].dataType, TimestampType)
    assert isinstance(schema["collected_at"].dataType, TimestampType)
    assert isinstance(schema["published_date"].dataType, DateType)
    assert schema["published_at"].nullable is True
    assert schema["published_date"].nullable is True
    assert schema["author"].nullable is True
    assert schema["clean_content"].nullable is False


def test_news_clean_encoding_is_contract_valid_and_preserves_nulls() -> None:
    key, value = encode_news_clean_record(_record())
    payload = json.loads(value)

    assert key == ARTICLE_ID
    assert tuple(payload) == SILVER_FIELD_NAMES
    assert payload["published_at"] == "2026-12-05T01:00:00Z"
    assert payload["collected_at"] == "2026-12-05T03:00:00Z"
    assert payload["published_date"] == "2026-12-05"
    assert payload["author"] is None
    assert validate_news_clean_message(key, value) == payload


def test_news_clean_rejects_ineligible_silver_status() -> None:
    key, value = encode_news_clean_record(_record("INVALID"), validate=False)

    with pytest.raises(SilverContractViolation, match="VALID"):
        validate_news_clean_message(key, value)


def test_news_clean_rejects_key_that_differs_from_article_identity() -> None:
    _, value = encode_news_clean_record(_record())

    with pytest.raises(SilverContractViolation, match="Kafka key does not match article_id"):
        validate_news_clean_message("a" * 64, value)
