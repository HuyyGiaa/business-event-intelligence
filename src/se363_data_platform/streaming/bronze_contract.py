"""P0 contract validation and Spark type mapping for ``news.raw``."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from jsonschema import FormatChecker, ValidationError, validators
from pyspark.sql.types import StringType, StructField, StructType, TimestampType
from referencing import Registry, Resource
from se363_contracts.semantics import article_id_for

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
NEWS_RAW_SCHEMA_PATH = REPOSITORY_ROOT / "contracts/kafka/news.raw.schema.json"

BRONZE_FIELD_NAMES = (
    "ingestion_id",
    "source",
    "source_item_id",
    "original_url",
    "raw_title",
    "raw_content",
    "raw_html",
    "raw_object_uri",
    "published_at_raw",
    "collected_at",
    "content_hash",
    "collector_version",
    "schema_version",
    "ingestion_timestamp",
)

_NULLABLE_FIELDS = {
    "source_item_id",
    "raw_title",
    "raw_content",
    "raw_html",
    "raw_object_uri",
    "published_at_raw",
    "content_hash",
}


class ContractViolation(ValueError):
    """Raised when a Kafka record does not satisfy the P0 ``news.raw`` contract."""


def decode_news_raw_message(key: str, value: str) -> dict[str, Any]:
    """Validate a Kafka key/value pair and map its timestamps to Python values."""

    try:
        payload = json.loads(value)
    except json.JSONDecodeError as error:
        raise ContractViolation(f"Kafka value is not valid JSON: {error.msg}") from error
    if not isinstance(payload, dict):
        raise ContractViolation("Kafka value must be a JSON object")

    try:
        _news_raw_validator().validate({"key": key, "value": payload})
    except ValidationError as error:
        raise ContractViolation(error.message) from error

    expected_key = article_id_for(str(payload["source"]), str(payload["original_url"]))
    if key != expected_key:
        raise ContractViolation("Kafka key does not match article_id")

    decoded = {field: payload[field] for field in BRONZE_FIELD_NAMES}
    decoded["collected_at"] = _parse_timestamp(str(payload["collected_at"]))
    decoded["ingestion_timestamp"] = _parse_timestamp(str(payload["ingestion_timestamp"]))
    return decoded


def bronze_schema() -> StructType:
    """Return the strict Spark representation of ``bronze.news_articles``."""

    timestamp_fields = {"collected_at", "ingestion_timestamp"}
    return StructType(
        [
            StructField(
                name,
                TimestampType() if name in timestamp_fields else StringType(),
                nullable=name in _NULLABLE_FIELDS,
            )
            for name in BRONZE_FIELD_NAMES
        ]
    )


def _news_raw_validator() -> Any:
    schema = json.loads(NEWS_RAW_SCHEMA_PATH.read_text(encoding="utf-8"))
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


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
