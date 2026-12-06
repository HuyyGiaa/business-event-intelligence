"""Deterministic, replay-safe Silver article version persistence."""

from __future__ import annotations

from delta.tables import DeltaTable
from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType, StringType, StructField, StructType
from pyspark.sql.window import Window

from .silver_contract import SILVER_FIELD_NAMES, silver_schema
from .silver_stream import NORMALIZATION_ERROR_COLUMN, normalize_bronze_records


class InvalidSilverBatch(RuntimeError):
    """Raised before persistence when Bronze cannot form a canonical article."""


class LateRevisionError(RuntimeError):
    """Raised when a new hash predates an already-versioned revision."""


def commit_silver_batch(batch: DataFrame, batch_id: int, table_path: str) -> DataFrame:
    """Normalize observations and idempotently merge canonical Silver revisions."""

    spark = batch.sparkSession
    normalized = normalize_bronze_records(batch).cache()
    try:
        invalid = normalized.filter(F.col(NORMALIZATION_ERROR_COLUMN).isNotNull())
        evidence = invalid.select("ingestion_id", NORMALIZATION_ERROR_COLUMN).limit(10).collect()
        if evidence:
            details = "; ".join(
                f"{row.ingestion_id}: {row._normalization_error}" for row in evidence
            )
            raise InvalidSilverBatch(f"invalid Silver batch_id={batch_id}: {details}")

        candidates = (
            normalized.filter(F.col(NORMALIZATION_ERROR_COLUMN).isNull())
            .drop(NORMALIZATION_ERROR_COLUMN)
            .withColumn(
                "_candidate_rank",
                F.row_number().over(
                    Window.partitionBy("article_id", "content_hash").orderBy(
                        F.col("collected_at").asc(), F.col("ingestion_id").asc()
                    )
                ),
            )
            .filter(F.col("_candidate_rank") == 1)
            .drop("_candidate_rank")
            .cache()
        )
        try:
            if candidates.isEmpty():
                return spark.createDataFrame([], _affected_schema())

            _ensure_silver_table(spark, table_path)
            existing = spark.read.format("delta").load(table_path)
            existing_hashes = existing.select(
                "article_id",
                "content_hash",
                "article_version",
                F.col("collected_at").alias("_existing_collected_at"),
            )
            new_candidates = candidates.join(
                existing_hashes.select("article_id", "content_hash"),
                ["article_id", "content_hash"],
                "left_anti",
            )

            latest_existing = existing.groupBy("article_id").agg(
                F.max("collected_at").alias("_latest_existing_collected_at"),
                F.max("article_version").alias("_max_article_version"),
            )
            late = (
                new_candidates.join(latest_existing, "article_id", "inner")
                .filter(F.col("collected_at") <= F.col("_latest_existing_collected_at"))
                .select(
                    "ingestion_id",
                    "article_id",
                    "collected_at",
                    "_latest_existing_collected_at",
                )
                .limit(10)
                .collect()
            )
            if late:
                details = "; ".join(
                    f"{row.ingestion_id}/{row.article_id}: collected_at={row.collected_at} "
                    f"<= latest={row._latest_existing_collected_at}"
                    for row in late
                )
                raise LateRevisionError(f"late Silver revision batch_id={batch_id}: {details}")

            versioned = _assign_versions(new_candidates, latest_existing)
            if not versioned.isEmpty():
                (
                    DeltaTable.forPath(spark, table_path)
                    .alias("existing")
                    .merge(
                        versioned.alias("incoming"),
                        "existing.article_id = incoming.article_id AND "
                        "existing.article_version = incoming.article_version",
                    )
                    .whenNotMatchedInsertAll()
                    .execute()
                )

            _update_earliest_observation(candidates, table_path)
            target = spark.read.format("delta").load(table_path)
            return (
                candidates.select("article_id", "content_hash")
                .join(target, ["article_id", "content_hash"], "inner")
                .select("article_id", "article_version")
                .distinct()
            )
        finally:
            candidates.unpersist()
    finally:
        normalized.unpersist()


def _assign_versions(new_candidates: DataFrame, latest_existing: DataFrame) -> DataFrame:
    ordered = Window.partitionBy("article_id").orderBy(
        F.col("collected_at").asc(), F.col("ingestion_id").asc()
    )
    return (
        new_candidates.join(
            latest_existing.select("article_id", "_max_article_version"),
            "article_id",
            "left",
        )
        .withColumn("_max_article_version", F.coalesce("_max_article_version", F.lit(0)))
        .withColumn(
            "article_version",
            (F.col("_max_article_version") + F.row_number().over(ordered)).cast("int"),
        )
        .withColumn(
            "processing_status",
            F.when(F.col("language") != "vi", F.lit("INVALID"))
            .when(F.col("article_version") == 1, F.lit("VALID"))
            .otherwise(F.lit("VALID_REVISED")),
        )
        .select(*SILVER_FIELD_NAMES)
    )


def _update_earliest_observation(candidates: DataFrame, table_path: str) -> None:
    earliest = candidates.groupBy("article_id", "content_hash").agg(
        F.min("collected_at").alias("collected_at")
    )
    (
        DeltaTable.forPath(candidates.sparkSession, table_path)
        .alias("existing")
        .merge(
            earliest.alias("incoming"),
            "existing.article_id = incoming.article_id AND "
            "existing.content_hash = incoming.content_hash",
        )
        .whenMatchedUpdate(
            condition="incoming.collected_at < existing.collected_at",
            set={"collected_at": "incoming.collected_at"},
        )
        .execute()
    )


def _ensure_silver_table(spark: object, table_path: str) -> None:
    if not DeltaTable.isDeltaTable(spark, table_path):
        (
            DeltaTable.createIfNotExists(spark)
            .location(table_path)
            .addColumns(silver_schema())
            .execute()
        )


def _affected_schema() -> StructType:
    return StructType(
        [
            StructField("article_id", StringType(), False),
            StructField("article_version", IntegerType(), False),
        ]
    )
