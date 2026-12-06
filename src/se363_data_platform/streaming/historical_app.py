"""Bounded historical JSONL ingestion through the shared Bronze and Silver paths."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, StringType, StructField, StructType

from se363_contracts.semantics import article_id_for
from se363_data_platform.streaming.bronze_contract import (
    BRONZE_FIELD_NAMES,
    bronze_schema,
    decode_news_raw_message,
)
from se363_data_platform.streaming.bronze_delta import (
    InvalidBronzeBatch,
    merge_bronze_batch,
    validate_bronze_batch,
)
from se363_data_platform.streaming.bronze_stream import ERROR_COLUMN
from se363_data_platform.streaming.silver_app import SilverStreamingConfig
from se363_data_platform.streaming.silver_app import run as run_silver
from se363_data_platform.streaming.silver_normalization import (
    VIETNAM_TIMEZONE,
    publication_timestamp,
)

EXECUTION_MODES = ("bronze-only", "bronze-silver")


class HistoricalFilterError(RuntimeError):
    """Raised when explicit historical bounds cannot be applied safely."""


@dataclass(frozen=True)
class HistoricalBatchConfig:
    input_path: str
    bronze_path: str
    silver_path: str
    checkpoint_path: str
    publication_state_path: str
    max_records: int
    source: str | None = None
    published_from: date | None = None
    published_to: date | None = None
    execution_mode: str = "bronze-silver"
    brokers: str = "unused:9092"
    fail_after_bronze_commit: bool = False

    def __post_init__(self) -> None:
        if not self.input_path.strip():
            raise ValueError("input_path must not be empty")
        if self.max_records <= 0:
            raise ValueError("max_records must be positive")
        if self.execution_mode not in EXECUTION_MODES:
            raise ValueError(f"execution_mode must be one of {EXECUTION_MODES}")
        if (
            self.published_from
            and self.published_to
            and self.published_from > self.published_to
        ):
            raise ValueError("published_from must not be after published_to")
        paths = [
            Path(self.bronze_path),
            Path(self.silver_path),
            Path(self.checkpoint_path),
            Path(self.publication_state_path),
        ]
        if len(set(paths)) != len(paths):
            raise ValueError(
                "Bronze, Silver, checkpoint and publication state paths must be different"
            )


def read_bounded_historical_records(
    spark: SparkSession, config: HistoricalBatchConfig
) -> DataFrame:
    """Read, validate, filter and deterministically bound Bronze-compatible JSONL."""

    raw = (
        spark.read.text(config.input_path)
        .withColumn("_input_path", F.input_file_name())
        .withColumn("_input_offset", F.monotonically_increasing_id())
    )
    decode = F.udf(_decode_historical_line, _decoded_schema())
    decoded = raw.withColumn("_decoded", decode("value")).select(
        *(F.col(f"_decoded.{name}").alias(name) for name in BRONZE_FIELD_NAMES),
        F.col("_input_path").alias("_kafka_topic"),
        F.lit(0).alias("_kafka_partition"),
        F.col("_input_offset").alias("_kafka_offset"),
        F.col(f"_decoded.{ERROR_COLUMN}").alias(ERROR_COLUMN),
    )
    try:
        validate_bronze_batch(decoded, 0)
    except InvalidBronzeBatch as error:
        raise InvalidBronzeBatch(f"invalid historical input: {error}") from error

    selected = decoded
    if config.source:
        selected = selected.filter(
            F.lower(F.trim(F.col("source"))) == config.source.strip().lower()
        )

    if config.published_from or config.published_to:
        publication_date = F.udf(_publication_date, DateType())
        selected = selected.withColumn(
            "_published_date_filter", publication_date("published_at_raw")
        )
        missing = (
            selected.filter(F.col("_published_date_filter").isNull())
            .select("ingestion_id", "published_at_raw")
            .limit(10)
            .collect()
        )
        if missing:
            evidence = ", ".join(
                f"{row.ingestion_id}={row.published_at_raw!r}" for row in missing
            )
            raise HistoricalFilterError(
                "published_at_raw is missing or invalid for date-bounded record(s): "
                + evidence
            )
        if config.published_from:
            selected = selected.filter(
                F.col("_published_date_filter") >= F.lit(config.published_from)
            )
        if config.published_to:
            selected = selected.filter(
                F.col("_published_date_filter") <= F.lit(config.published_to)
            )
        selected = selected.drop("_published_date_filter")

    return selected.orderBy("collected_at", "ingestion_id").limit(config.max_records)


def run(config: HistoricalBatchConfig) -> dict[str, Any]:
    """Commit one bounded Bronze batch, then optionally catch Silver up once."""

    spark = _spark_session()
    try:
        selected = read_bounded_historical_records(spark, config).cache()
        selected_count = selected.count()
        merge_bronze_batch(selected, 0, config.bronze_path)
    finally:
        spark.stop()

    if config.fail_after_bronze_commit:
        raise RuntimeError(
            "injected failure after Bronze commit and before Silver processing"
        )

    if config.execution_mode == "bronze-silver":
        run_silver(
            SilverStreamingConfig(
                brokers=config.brokers,
                bronze_path=config.bronze_path,
                silver_path=config.silver_path,
                publication_state_path=config.publication_state_path,
                checkpoint_path=config.checkpoint_path,
                trigger_interval="2 seconds",
                source_wait_timeout_seconds=0,
                available_now=True,
                publish_news_clean=False,
            )
        )
    return {
        "input_path": config.input_path,
        "selected_records": selected_count,
        "execution_mode": config.execution_mode,
        "news_clean_published": False,
    }


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-historical-batch")
    parser.add_argument("--input", required=True)
    parser.add_argument("--source")
    parser.add_argument("--published-from", type=date.fromisoformat)
    parser.add_argument("--published-to", type=date.fromisoformat)
    parser.add_argument("--max-records", type=int, required=True)
    parser.add_argument("--bronze-path", required=True)
    parser.add_argument("--silver-path", required=True)
    parser.add_argument("--checkpoint-path", required=True)
    parser.add_argument("--publication-state-path", required=True)
    parser.add_argument(
        "--execution-mode", choices=EXECUTION_MODES, default="bronze-silver"
    )
    parser.add_argument("--brokers", default="unused:9092")
    parser.add_argument("--fail-after-bronze-commit", action="store_true")
    options = parser.parse_args(arguments)
    result = run(
        HistoricalBatchConfig(
            input_path=options.input,
            source=options.source,
            published_from=options.published_from,
            published_to=options.published_to,
            max_records=options.max_records,
            bronze_path=options.bronze_path,
            silver_path=options.silver_path,
            checkpoint_path=options.checkpoint_path,
            publication_state_path=options.publication_state_path,
            execution_mode=options.execution_mode,
            brokers=options.brokers,
            fail_after_bronze_commit=options.fail_after_bronze_commit,
        )
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


def _decoded_schema() -> StructType:
    error_tolerant_fields = [
        StructField(field.name, field.dataType, True)
        for field in bronze_schema().fields
    ]
    return StructType(
        [*error_tolerant_fields, StructField(ERROR_COLUMN, StringType(), True)]
    )


def _decode_historical_line(value: str | None) -> dict[str, Any]:
    if value is None:
        return _invalid_decoded("JSONL value must not be null")
    try:
        payload = json.loads(value)
        if not isinstance(payload, dict):
            raise TypeError("JSONL value must be an object")
        key = article_id_for(str(payload["source"]), str(payload["original_url"]))
        decoded = decode_news_raw_message(key, value)
    except (KeyError, TypeError, ValueError) as error:
        return _invalid_decoded(str(error))
    return {**decoded, ERROR_COLUMN: None}


def _invalid_decoded(message: str) -> dict[str, Any]:
    return {**{name: None for name in BRONZE_FIELD_NAMES}, ERROR_COLUMN: message}


def _publication_date(value: str | None) -> date | None:
    parsed = publication_timestamp(value)
    return parsed.astimezone(VIETNAM_TIMEZONE).date() if parsed else None


def _spark_session() -> SparkSession:
    return (
        SparkSession.builder.appName("se363-historical-batch")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .getOrCreate()
    )


if __name__ == "__main__":
    raise SystemExit(main())
