import os
import subprocess
import sys
from pathlib import Path

import pytest

from se363_data_platform.streaming import silver_app
from se363_data_platform.streaming.silver_app import SilverStreamingConfig

ROOT = Path(__file__).parents[2]


class _Affected:
    def __init__(self, empty: bool) -> None:
        self.empty = empty

    def isEmpty(self) -> bool:
        return self.empty


def test_silver_config_requires_distinct_source_sink_state_and_checkpoint_paths() -> None:
    values = {
        "brokers": "redpanda:9092",
        "bronze_path": "/data/bronze/news_articles",
        "silver_path": "/data/silver/articles",
        "publication_state_path": "/data/state/news_clean_publications",
        "checkpoint_path": "/data/checkpoints/bronze_to_silver",
        "trigger_interval": "2 seconds",
    }

    SilverStreamingConfig(**values)
    for field in (
        "silver_path",
        "publication_state_path",
        "checkpoint_path",
    ):
        invalid = dict(values)
        invalid[field] = values["bronze_path"]
        with pytest.raises(ValueError, match="must be different"):
            SilverStreamingConfig(**invalid)


def test_silver_entrypoint_is_directly_executable() -> None:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "src/se363_data_platform/streaming/silver_app.py"),
            "--help",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "--bronze-path" in result.stdout
    assert "--silver-path" in result.stdout
    assert "--publication-state-path" in result.stdout
    assert "--fail-after-silver-commit" in result.stdout


def test_empty_micro_batch_does_not_publish_or_inject_failure(monkeypatch) -> None:
    config = SilverStreamingConfig(
        brokers="redpanda:9092",
        bronze_path="/data/bronze/news_articles",
        silver_path="/data/silver/articles",
        publication_state_path="/data/state/news_clean_publications",
        checkpoint_path="/data/checkpoints/bronze_to_silver",
        trigger_interval="2 seconds",
        fail_after_silver_commit=True,
    )
    monkeypatch.setattr(silver_app, "commit_silver_batch", lambda *_args: _Affected(True))

    def unexpected_publish(*_args, **_kwargs) -> None:
        raise AssertionError("empty batches must not reach Kafka reconciliation")

    monkeypatch.setattr(silver_app, "reconcile_news_clean", unexpected_publish)

    silver_app.process_silver_batch(object(), 0, config=config)


def test_process_only_batch_commits_silver_without_kafka_publication(
    monkeypatch,
) -> None:
    config = SilverStreamingConfig(
        brokers="unused:9092",
        bronze_path="/data/bronze/news_articles",
        silver_path="/data/silver/articles",
        publication_state_path="/data/state/news_clean_publications",
        checkpoint_path="/data/checkpoints/bronze_to_silver",
        trigger_interval="2 seconds",
        publish_news_clean=False,
    )
    monkeypatch.setattr(silver_app, "commit_silver_batch", lambda *_args: _Affected(False))

    def unexpected_publish(*_args, **_kwargs) -> None:
        raise AssertionError("historical process-only batches must not publish news.clean")

    monkeypatch.setattr(silver_app, "reconcile_news_clean", unexpected_publish)

    silver_app.process_silver_batch(object(), 7, config=config)


def test_remote_delta_source_is_checked_through_delta_api(monkeypatch) -> None:
    checked: list[tuple[object, str]] = []
    spark = object()

    def is_delta_table(candidate_spark: object, path: str) -> bool:
        checked.append((candidate_spark, path))
        return True

    monkeypatch.setattr(silver_app.DeltaTable, "isDeltaTable", is_delta_table)

    silver_app._wait_for_delta_source(
        spark,
        "s3a://se363-lakehouse/bronze/news_articles",
        timeout_seconds=0,
    )

    assert checked == [(spark, "s3a://se363-lakehouse/bronze/news_articles")]
