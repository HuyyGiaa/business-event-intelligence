"""Idempotent Delta persistence for Bronze ingestion observations."""

from __future__ import annotations

from functools import reduce

from delta.tables import DeltaTable
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from .bronze_contract import BRONZE_FIELD_NAMES, bronze_schema
from .bronze_stream import ERROR_COLUMN


class InvalidBronzeBatch(RuntimeError):
    """Raised before persistence when a micro-batch violates the P0 contract."""


class IngestionConflict(RuntimeError):
    """Raised when one ingestion identity is associated with different payloads."""


def validate_bronze_batch(batch: DataFrame, batch_id: int) -> DataFrame:
    """Validate a P3-A-shaped batch and return its 14 Bronze contract columns."""

    invalid = batch.filter(F.col(ERROR_COLUMN).isNotNull())
    invalid_evidence = invalid.select(
        "_kafka_topic",
        "_kafka_partition",
        "_kafka_offset",
        ERROR_COLUMN,
    ).limit(10)
    evidence = invalid_evidence.collect()
    if evidence:
        details = "; ".join(
            f"{row._kafka_topic}:{row._kafka_partition}@{row._kafka_offset}: {row._contract_error}"
            for row in evidence
        )
        raise InvalidBronzeBatch(f"invalid Bronze batch_id={batch_id}: {details}")

    return batch.select(*BRONZE_FIELD_NAMES)


def merge_bronze_batch(batch: DataFrame, batch_id: int, table_path: str) -> None:
    """Fail invalid batches and idempotently insert observations by ``ingestion_id``."""

    observations = validate_bronze_batch(batch, batch_id)
    if observations.isEmpty():
        return

    fingerprint = F.to_json(F.struct(*(F.col(name) for name in BRONZE_FIELD_NAMES)))
    conflicting_ids = (
        observations.groupBy("ingestion_id")
        .agg(F.countDistinct(fingerprint).alias("payload_count"))
        .filter(F.col("payload_count") > 1)
        .select("ingestion_id")
        .limit(10)
        .collect()
    )
    if conflicting_ids:
        raise IngestionConflict(
            "conflicting payloads within batch for ingestion_id(s): "
            + ", ".join(row.ingestion_id for row in conflicting_ids)
        )

    source = observations.dropDuplicates(["ingestion_id"])
    spark = batch.sparkSession
    if not DeltaTable.isDeltaTable(spark, table_path):
        (
            DeltaTable.createIfNotExists(spark)
            .location(table_path)
            .addColumns(bronze_schema())
            .execute()
        )

    target = DeltaTable.forPath(spark, table_path)
    target_rows = target.toDF()
    equal_payload: Column = reduce(
        lambda left, right: left & right,
        (
            F.col(f"existing.{name}").eqNullSafe(F.col(f"incoming.{name}"))
            for name in BRONZE_FIELD_NAMES
        ),
    )
    existing_conflicts = (
        target_rows.alias("existing")
        .join(
            source.alias("incoming"),
            F.col("existing.ingestion_id") == F.col("incoming.ingestion_id"),
            how="inner",
        )
        .filter(~equal_payload)
        .select(F.col("existing.ingestion_id").alias("ingestion_id"))
        .limit(10)
        .collect()
    )
    if existing_conflicts:
        raise IngestionConflict(
            "existing ingestion_id has a different payload: "
            + ", ".join(row.ingestion_id for row in existing_conflicts)
        )

    (
        target.alias("existing")
        .merge(
            source.alias("incoming"),
            "existing.ingestion_id = incoming.ingestion_id",
        )
        .whenNotMatchedInsertAll()
        .execute()
    )
