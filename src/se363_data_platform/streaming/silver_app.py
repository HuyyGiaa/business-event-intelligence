"""Entrypoint for Bronze Delta to Silver Delta and ``news.clean``."""

from __future__ import annotations

import argparse
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession

from se363_data_platform.streaming.silver_delta import commit_silver_batch
from se363_data_platform.streaming.silver_publish import reconcile_news_clean


class InjectedPostCommitFailure(RuntimeError):
    """Deliberate local-smoke failure after Silver commit and before Kafka."""


@dataclass(frozen=True)
class SilverStreamingConfig:
    brokers: str
    bronze_path: str
    silver_path: str
    publication_state_path: str
    checkpoint_path: str
    trigger_interval: str
    source_wait_timeout_seconds: int = 120
    available_now: bool = False
    fail_after_silver_commit: bool = False
    publish_news_clean: bool = True

    def __post_init__(self) -> None:
        for name in (
            "brokers",
            "bronze_path",
            "silver_path",
            "publication_state_path",
            "checkpoint_path",
            "trigger_interval",
        ):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} must not be empty")
        paths = [
            Path(self.bronze_path),
            Path(self.silver_path),
            Path(self.publication_state_path),
            Path(self.checkpoint_path),
        ]
        if len(set(paths)) != len(paths):
            raise ValueError(
                "Bronze, Silver, publication state and checkpoint paths must be different"
            )
        if self.source_wait_timeout_seconds < 0:
            raise ValueError("source_wait_timeout_seconds must not be negative")


def process_silver_batch(batch: DataFrame, batch_id: int, *, config: SilverStreamingConfig) -> None:
    """Commit Silver first, then reconcile Kafka publication acknowledgements."""

    affected = commit_silver_batch(batch, batch_id, config.silver_path)
    if affected.isEmpty():
        return
    if config.fail_after_silver_commit:
        raise InjectedPostCommitFailure(
            f"injected failure after Silver batch_id={batch_id} commit and before news.clean"
        )
    if not config.publish_news_clean:
        return
    reconcile_news_clean(
        affected,
        silver_path=config.silver_path,
        publication_state_path=config.publication_state_path,
        brokers=config.brokers,
    )


def run(config: SilverStreamingConfig) -> None:
    """Run until stopped, available-now completion, or an unsafe batch fails."""

    spark = _spark_session()
    _wait_for_delta_source(spark, config.bronze_path, config.source_wait_timeout_seconds)
    bronze = spark.readStream.format("delta").load(config.bronze_path)
    writer = (
        bronze.writeStream.queryName("bronze_to_silver_and_news_clean")
        .option("checkpointLocation", config.checkpoint_path)
        .foreachBatch(partial(process_silver_batch, config=config))
    )
    if config.available_now:
        writer = writer.trigger(availableNow=True)
    else:
        writer = writer.trigger(processingTime=config.trigger_interval)
    query = writer.start()
    try:
        query.awaitTermination()
    finally:
        if query.isActive:
            query.stop()
        spark.stop()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-silver-stream")
    parser.add_argument("--brokers", required=True)
    parser.add_argument("--bronze-path", required=True)
    parser.add_argument("--silver-path", required=True)
    parser.add_argument("--publication-state-path", required=True)
    parser.add_argument("--checkpoint-path", required=True)
    parser.add_argument("--trigger-interval", default="2 seconds")
    parser.add_argument("--source-wait-timeout-seconds", type=int, default=120)
    parser.add_argument("--available-now", action="store_true")
    parser.add_argument("--fail-after-silver-commit", action="store_true")
    parser.add_argument(
        "--no-publish-news-clean",
        action="store_true",
        help="advance Silver/checkpoint without publishing historical rows",
    )
    options = parser.parse_args(arguments)
    run(
        SilverStreamingConfig(
            brokers=options.brokers,
            bronze_path=options.bronze_path,
            silver_path=options.silver_path,
            publication_state_path=options.publication_state_path,
            checkpoint_path=options.checkpoint_path,
            trigger_interval=options.trigger_interval,
            source_wait_timeout_seconds=options.source_wait_timeout_seconds,
            available_now=options.available_now,
            fail_after_silver_commit=options.fail_after_silver_commit,
            publish_news_clean=not options.no_publish_news_clean,
        )
    )
    return 0


def _wait_for_delta_source(spark: SparkSession, path: str, timeout_seconds: int) -> None:
    deadline = time.monotonic() + timeout_seconds
    while not DeltaTable.isDeltaTable(spark, path):
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Bronze Delta source was not available at {path}")
        time.sleep(1)


def _spark_session() -> SparkSession:
    return (
        SparkSession.builder.appName("se363-bronze-to-silver")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .getOrCreate()
    )


if __name__ == "__main__":
    raise SystemExit(main())
