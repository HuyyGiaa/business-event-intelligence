import os
import subprocess
import sys
from pathlib import Path

import pytest
from se363_data_platform.streaming.bronze_app import BronzeStreamingConfig


def test_streaming_config_requires_separate_absolute_table_and_checkpoint_paths(
    tmp_path: Path,
) -> None:
    table = tmp_path / "bronze"
    checkpoint = tmp_path / "checkpoint"

    config = BronzeStreamingConfig(
        brokers="redpanda:9092",
        table_path=str(table),
        checkpoint_path=str(checkpoint),
        trigger_interval="2 seconds",
    )

    assert config.topic == "news.raw"
    assert config.starting_offsets == "earliest"

    with pytest.raises(ValueError, match="must be different"):
        BronzeStreamingConfig(
            brokers="redpanda:9092",
            table_path=str(table),
            checkpoint_path=str(table),
            trigger_interval="2 seconds",
        )


@pytest.mark.parametrize("field", ["brokers", "table_path", "checkpoint_path"])
def test_streaming_config_rejects_empty_required_value(field: str) -> None:
    values = {
        "brokers": "redpanda:9092",
        "table_path": "/data/bronze/news_articles",
        "checkpoint_path": "/data/checkpoints/news_raw_to_bronze",
        "trigger_interval": "2 seconds",
    }
    values[field] = ""

    with pytest.raises(ValueError, match=field):
        BronzeStreamingConfig(**values)


def test_spark_submit_entrypoint_can_run_as_a_file() -> None:
    repository_root = Path(__file__).parents[2]
    script = repository_root / "src/se363_data_platform/streaming/bronze_app.py"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(repository_root / "src")

    result = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=repository_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "--checkpoint-path" in result.stdout
