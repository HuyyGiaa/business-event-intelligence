"""Entrypoint for ``news.raw`` to ``bronze.news_articles`` streaming."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from pyspark.sql import SparkSession

from se363_data_platform.streaming.bronze_delta import merge_bronze_batch
from se363_data_platform.streaming.bronze_stream import parse_kafka_records


@dataclass(frozen=True)
class BronzeStreamingConfig:
    brokers: str
    table_path: str
    checkpoint_path: str
    trigger_interval: str
    topic: str = "news.raw"
    starting_offsets: str = "earliest"

    def __post_init__(self) -> None:
        for name in ("brokers", "table_path", "checkpoint_path", "trigger_interval"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} must not be empty")
        if Path(self.table_path) == Path(self.checkpoint_path):
            raise ValueError("table_path and checkpoint_path must be different")


def run(config: BronzeStreamingConfig) -> None:
    """Run until stopped or until an unsafe micro-batch fails."""

    spark = _spark_session()
    kafka_records = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", config.brokers)
        .option("subscribe", config.topic)
        .option("startingOffsets", config.starting_offsets)
        .option("failOnDataLoss", "true")
        .load()
    )
    parsed = parse_kafka_records(kafka_records)
    query = (
        parsed.writeStream.queryName("news_raw_to_bronze")
        .option("checkpointLocation", config.checkpoint_path)
        .foreachBatch(partial(merge_bronze_batch, table_path=config.table_path))
        .trigger(processingTime=config.trigger_interval)
        .start()
    )
    try:
        query.awaitTermination()
    finally:
        if query.isActive:
            query.stop()
        spark.stop()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-bronze-stream")
    parser.add_argument("--brokers", required=True)
    parser.add_argument("--table-path", required=True)
    parser.add_argument("--checkpoint-path", required=True)
    parser.add_argument("--trigger-interval", default="2 seconds")
    options = parser.parse_args(arguments)
    run(
        BronzeStreamingConfig(
            brokers=options.brokers,
            table_path=options.table_path,
            checkpoint_path=options.checkpoint_path,
            trigger_interval=options.trigger_interval,
        )
    )
    return 0


def _spark_session() -> SparkSession:
    return (
        SparkSession.builder.appName("se363-news-raw-to-bronze")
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
