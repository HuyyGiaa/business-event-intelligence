"""Kafka parsing for the P3-A Bronze Structured Streaming application."""

from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from .bronze_contract import (
    BRONZE_FIELD_NAMES,
    ContractViolation,
    bronze_schema,
    decode_news_raw_message,
)

ERROR_COLUMN = "_contract_error"
KAFKA_METADATA_COLUMNS = (
    "_kafka_topic",
    "_kafka_partition",
    "_kafka_offset",
)


def parse_kafka_records(kafka_records: DataFrame) -> DataFrame:
    """Validate and parse Kafka binary key/value rows without silent rejection."""

    validation_error = F.udf(_validation_error, StringType())
    staged = (
        kafka_records.withColumn("_key", F.col("key").cast("string"))
        .withColumn("_value", F.col("value").cast("string"))
        .withColumn(ERROR_COLUMN, validation_error(F.col("_key"), F.col("_value")))
        .withColumn(
            "_bronze",
            F.from_json(
                F.col("_value"),
                bronze_schema(),
                {
                    "mode": "PERMISSIVE",
                    "timestampFormat": "yyyy-MM-dd'T'HH:mm:ssXXX",
                    "timeZone": "UTC",
                },
            ),
        )
    )
    return staged.select(
        *(F.col(f"_bronze.{name}").alias(name) for name in BRONZE_FIELD_NAMES),
        F.col("topic").alias("_kafka_topic"),
        F.col("partition").alias("_kafka_partition"),
        F.col("offset").alias("_kafka_offset"),
        F.col(ERROR_COLUMN),
    )


def _validation_error(key: str | None, value: str | None) -> str | None:
    if key is None:
        return "Kafka key must not be null"
    if value is None:
        return "Kafka value must not be null"
    try:
        decode_news_raw_message(key, value)
    except ContractViolation as error:
        return str(error)
    return None
