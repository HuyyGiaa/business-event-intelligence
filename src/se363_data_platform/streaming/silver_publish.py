"""Acknowledgement-aware ``news.clean`` publishing and reconciliation state."""

from __future__ import annotations

from datetime import datetime, timezone

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, Row
from pyspark.sql import functions as F
from pyspark.sql.types import (
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from .silver_contract import (
    SILVER_FIELD_NAMES,
    SilverContractViolation,
    encode_news_clean_record,
)

NEWS_CLEAN_TOPIC = "news.clean"
MESSAGE_ERROR_COLUMN = "_contract_error"
PUBLICATION_STATE_SCHEMA = StructType(
    [
        StructField("article_id", StringType(), False),
        StructField("article_version", IntegerType(), False),
        StructField("published_at", TimestampType(), False),
    ]
)
MESSAGE_SCHEMA = StructType(
    [
        StructField("key", StringType(), True),
        StructField("value", StringType(), True),
        StructField(MESSAGE_ERROR_COLUMN, StringType(), True),
    ]
)


class NewsCleanPublishError(RuntimeError):
    """Raised when valid pending Silver rows cannot be safely published."""


def pending_news_clean_publications(
    affected: DataFrame, silver_path: str, publication_state_path: str
) -> DataFrame:
    """Return eligible affected revisions without a recorded broker acknowledgement."""

    spark = affected.sparkSession
    silver = spark.read.format("delta").load(silver_path)
    pending = (
        affected.select("article_id", "article_version")
        .distinct()
        .join(silver, ["article_id", "article_version"], "inner")
        .filter(F.col("processing_status").isin("VALID", "VALID_REVISED"))
    )
    if DeltaTable.isDeltaTable(spark, publication_state_path):
        acknowledged = spark.read.format("delta").load(publication_state_path)
        pending = pending.join(
            acknowledged.select("article_id", "article_version"),
            ["article_id", "article_version"],
            "left_anti",
        )
    return pending.select(*SILVER_FIELD_NAMES)


def prepare_news_clean_messages(pending: DataFrame) -> DataFrame:
    """Encode and validate Kafka key/value strings for pending Silver revisions."""

    encoder = F.udf(_encode_row, MESSAGE_SCHEMA)
    encoded = pending.withColumn(
        "_message", encoder(F.struct(*(F.col(name) for name in SILVER_FIELD_NAMES)))
    ).select("_message.*")
    errors = encoded.filter(F.col(MESSAGE_ERROR_COLUMN).isNotNull()).limit(10).collect()
    if errors:
        raise NewsCleanPublishError(
            "invalid news.clean publication(s): " + "; ".join(row._contract_error for row in errors)
        )
    return encoded.select("key", "value")


def publish_news_clean(pending: DataFrame, brokers: str) -> None:
    """Publish a bounded set and return only after Spark's Kafka write succeeds."""

    messages = prepare_news_clean_messages(pending)
    if messages.isEmpty():
        return
    (
        messages.select(
            F.col("key").cast("binary").alias("key"),
            F.col("value").cast("binary").alias("value"),
        )
        .write.format("kafka")
        .option("kafka.bootstrap.servers", brokers)
        .option("kafka.acks", "all")
        .option("topic", NEWS_CLEAN_TOPIC)
        .save()
    )


def mark_news_clean_published(pending: DataFrame, publication_state_path: str) -> None:
    """Record publication acknowledgement idempotently by logical revision identity."""

    if pending.isEmpty():
        return
    spark = pending.sparkSession
    if not DeltaTable.isDeltaTable(spark, publication_state_path):
        (
            DeltaTable.createIfNotExists(spark)
            .location(publication_state_path)
            .addColumns(PUBLICATION_STATE_SCHEMA)
            .execute()
        )
    acknowledged = (
        pending.select("article_id", "article_version")
        .distinct()
        .withColumn("published_at", F.lit(datetime.now(timezone.utc)).cast("timestamp"))
    )
    (
        DeltaTable.forPath(spark, publication_state_path)
        .alias("existing")
        .merge(
            acknowledged.alias("incoming"),
            "existing.article_id = incoming.article_id AND "
            "existing.article_version = incoming.article_version",
        )
        .whenNotMatchedInsertAll()
        .execute()
    )


def reconcile_news_clean(
    affected: DataFrame,
    *,
    silver_path: str,
    publication_state_path: str,
    brokers: str,
) -> int:
    """Publish unacknowledged eligible revisions, then persist acknowledgements."""

    pending = pending_news_clean_publications(affected, silver_path, publication_state_path).cache()
    try:
        count = pending.count()
        if count:
            publish_news_clean(pending, brokers)
            mark_news_clean_published(pending, publication_state_path)
        return count
    finally:
        pending.unpersist()


def _encode_row(row: Row) -> dict[str, str | None]:
    record = row.asDict(recursive=True)
    for field in ("published_at", "collected_at"):
        value = record.get(field)
        if isinstance(value, datetime) and value.tzinfo is None:
            record[field] = value.replace(tzinfo=timezone.utc)
    try:
        key, value = encode_news_clean_record(record)
    except (KeyError, TypeError, ValueError, SilverContractViolation) as error:
        return {"key": None, "value": None, MESSAGE_ERROR_COLUMN: str(error)}
    return {"key": key, "value": value, MESSAGE_ERROR_COLUMN: None}
