"""P0 Silver and ``news.clean`` contract mapping."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from jsonschema import FormatChecker, ValidationError, validators
from pyspark.sql.types import (
    DateType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)
from referencing import Registry, Resource

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
NEWS_CLEAN_SCHEMA_PATH = REPOSITORY_ROOT / "contracts/kafka/news.clean.schema.json"

SILVER_FIELD_NAMES = (
    "article_id",
    "article_version",
    "source",
    "canonical_url",
    "title",
    "clean_content",
    "published_at",
    "collected_at",
    "language",
    "author",
    "content_hash",
    "word_count",
    "published_date",
    "processing_status",
)


class SilverContractViolation(ValueError):
    """Raised when a Silver row or ``news.clean`` envelope violates P0."""


def silver_schema() -> StructType:
    """Return the strict Spark representation of ``silver.articles``."""

    return StructType(
        [
            StructField("article_id", StringType(), False),
            StructField("article_version", IntegerType(), False),
            StructField("source", StringType(), False),
            StructField("canonical_url", StringType(), False),
            StructField("title", StringType(), False),
            StructField("clean_content", StringType(), False),
            StructField("published_at", TimestampType(), True),
            StructField("collected_at", TimestampType(), False),
            StructField("language", StringType(), False),
            StructField("author", StringType(), True),
            StructField("content_hash", StringType(), False),
            StructField("word_count", IntegerType(), False),
            StructField("published_date", DateType(), True),
            StructField("processing_status", StringType(), False),
        ]
    )


def encode_news_clean_record(
    record: Mapping[str, Any], *, validate: bool = True
) -> tuple[str, str]:
    """Serialize one Silver revision with explicit UTC/date/null handling."""

    payload = {name: _json_value(record[name]) for name in SILVER_FIELD_NAMES}
    key = str(payload["article_id"])
    value = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if validate:
        validate_news_clean_message(key, value)
    return key, value


def validate_news_clean_message(key: str, value: str) -> dict[str, Any]:
    """Validate the complete Kafka envelope and its article identity key."""

    try:
        payload = json.loads(value)
    except json.JSONDecodeError as error:
        raise SilverContractViolation(f"Kafka value is not valid JSON: {error.msg}") from error
    if not isinstance(payload, dict):
        raise SilverContractViolation("Kafka value must be a JSON object")
    try:
        _news_clean_validator().validate({"key": key, "value": payload})
    except ValidationError as error:
        raise SilverContractViolation(error.message) from error
    if payload["article_id"] != key:
        raise SilverContractViolation("Kafka key does not match article_id")
    return payload


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise SilverContractViolation("timestamp values must include a timezone")
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    return value


@lru_cache(maxsize=1)
def _news_clean_validator() -> Any:
    schema = json.loads(NEWS_CLEAN_SCHEMA_PATH.read_text(encoding="utf-8"))
    validator_class = validators.validator_for(schema)
    validator_class.check_schema(schema)
    return validator_class(
        schema,
        registry=Registry(retrieve=_retrieve_schema),
        format_checker=FormatChecker(),
    )


def _retrieve_schema(uri: str) -> Resource:
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        path = Path(unquote(parsed.path))
    elif parsed.scheme == "https" and parsed.netloc == "se363.local":
        path = REPOSITORY_ROOT / parsed.path.lstrip("/")
    else:
        raise ValueError(f"unsupported schema URI: {uri}")
    return Resource.from_contents(json.loads(path.read_text(encoding="utf-8")))
