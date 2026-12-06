"""Spark mapping from Bronze observations to unversioned Silver candidates."""

from __future__ import annotations

from datetime import datetime, timezone

from pyspark.sql import DataFrame, Row
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DateType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from .bronze_contract import BRONZE_FIELD_NAMES
from .silver_normalization import SilverNormalizationError, normalize_bronze_observation

NORMALIZATION_ERROR_COLUMN = "_normalization_error"
NORMALIZED_FIELD_NAMES = (
    "ingestion_id",
    "article_id",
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
)

NORMALIZED_SCHEMA = StructType(
    [
        StructField("ingestion_id", StringType(), True),
        StructField("article_id", StringType(), True),
        StructField("source", StringType(), True),
        StructField("canonical_url", StringType(), True),
        StructField("title", StringType(), True),
        StructField("clean_content", StringType(), True),
        StructField("published_at", TimestampType(), True),
        StructField("collected_at", TimestampType(), True),
        StructField("language", StringType(), True),
        StructField("author", StringType(), True),
        StructField("content_hash", StringType(), True),
        StructField("word_count", IntegerType(), True),
        StructField("published_date", DateType(), True),
        StructField(NORMALIZATION_ERROR_COLUMN, StringType(), True),
    ]
)


def normalize_bronze_records(bronze: DataFrame) -> DataFrame:
    """Normalize every observation while retaining explicit row-level failures."""

    normalizer = F.udf(_normalize_row, NORMALIZED_SCHEMA)
    return bronze.withColumn(
        "_silver_candidate",
        normalizer(F.struct(*(F.col(name) for name in BRONZE_FIELD_NAMES))),
    ).select("_silver_candidate.*")


def _normalize_row(row: Row) -> dict[str, object]:
    observation = row.asDict(recursive=True)
    collected_at = observation.get("collected_at")
    if isinstance(collected_at, datetime) and collected_at.tzinfo is None:
        observation["collected_at"] = collected_at.replace(tzinfo=timezone.utc)
    try:
        normalized = normalize_bronze_observation(observation)
    except (KeyError, TypeError, ValueError, SilverNormalizationError) as error:
        return {
            "ingestion_id": str(observation.get("ingestion_id") or "<unknown>"),
            NORMALIZATION_ERROR_COLUMN: str(error),
        }
    return {**normalized, NORMALIZATION_ERROR_COLUMN: None}
