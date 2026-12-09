import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import pytest
from se363_collectors.kafka import ConfluentKafkaTransport, NewsRawProducer

pytestmark = pytest.mark.skipif(
    os.environ.get("SE363_RUN_P3C_INTEGRATION") != "1",
    reason="set SE363_RUN_P3C_INTEGRATION=1 with Docker available",
)

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests/fixtures"
PROJECT = f"p3c-parity-{uuid4().hex[:8]}"
COMPOSE = [
    "docker",
    "compose",
    "-p",
    PROJECT,
    "-f",
    "infra/docker/redpanda/docker-compose.yml",
    "-f",
    "infra/docker/spark-processing/docker-compose.yml",
]
SPARK = [
    "--master",
    "local[2]",
    "--packages",
    "io.delta:delta-spark_2.12:3.3.2",
    "--conf",
    "spark.jars.ivy=/opt/spark/ivy",
    "--conf",
    "spark.ui.showConsoleProgress=false",
    "--conf",
    "spark.sql.shuffle.partitions=4",
]


def _run(
    command: list[str], *, check: bool = True, timeout: int = 180
) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=check,
        timeout=timeout,
    )


def _output(result: subprocess.CompletedProcess) -> str:
    return result.stdout + result.stderr


def _historical(fixture: str, *, prefix: str = "historical", fail_after_bronze=False):
    command = [
        *COMPOSE,
        "run",
        "--rm",
        "--no-deps",
        "-v",
        f"{FIXTURES}:/data/input:ro",
        "spark-processing",
        *SPARK,
        "/opt/se363/src/se363_data_platform/streaming/historical_app.py",
        "--input",
        f"/data/input/{fixture}",
        "--max-records",
        "10",
        "--bronze-path",
        f"/data/bronze/{prefix}",
        "--silver-path",
        f"/data/silver/{prefix}",
        "--checkpoint-path",
        f"/data/checkpoints/{prefix}",
        "--publication-state-path",
        f"/data/state/{prefix}",
    ]
    if fail_after_bronze:
        command.append("--fail-after-bronze-commit")
    return _run(command, check=False)


def _readback(script: str, path: str) -> dict:
    result = _run(
        [
            *COMPOSE,
            "run",
            "--rm",
            "--no-deps",
            "--entrypoint",
            "/opt/spark/bin/spark-submit",
            "spark-processing",
            *SPARK,
            f"/opt/se363/src/se363_data_platform/streaming/{script}",
            "--table-path",
            path,
        ]
    )
    lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
    assert lines, result.stdout + result.stderr
    return json.loads(lines[-1])


def _wait_for_live_silver(expected: int) -> dict:
    deadline = time.monotonic() + 120
    last_error = "live Silver table was not ready"
    while time.monotonic() < deadline:
        try:
            summary = _readback("silver_readback.py", "/data/silver/articles")
            if summary["record_count"] == expected:
                return summary
            last_error = f"expected {expected}, received {summary['record_count']}"
        except subprocess.CalledProcessError as error:
            last_error = error.stderr[-2000:]
        time.sleep(1)
    raise AssertionError(last_error)


def _publish_live(*fixtures: str) -> None:
    producer = NewsRawProducer(
        transport=ConfluentKafkaTransport(brokers="localhost:19092"),
        retry_backoff_seconds=0.1,
    )
    try:
        for fixture in fixtures:
            for line in (FIXTURES / fixture).read_text(encoding="utf-8").splitlines():
                producer.publish(json.loads(line))
    finally:
        producer.close()


def test_real_historical_backfill_and_live_parity() -> None:
    try:
        initial = _historical("historical_batch_initial.jsonl")
        assert initial.returncode == 0, _output(initial)
        replay = _historical("historical_batch_initial.jsonl")
        assert replay.returncode == 0, _output(replay)
        incremental = _historical("historical_batch_incremental.jsonl")
        assert incremental.returncode == 0, _output(incremental)
        earlier_duplicate = _historical("historical_batch_earlier_duplicate.jsonl")
        assert earlier_duplicate.returncode == 0, _output(earlier_duplicate)
        marker = _historical("historical_batch_marker.jsonl")
        assert marker.returncode == 0, _output(marker)

        bronze = _readback("delta_readback.py", "/data/bronze/historical")
        historical = _readback("silver_readback.py", "/data/silver/historical")
        assert bronze["record_count"] == bronze["distinct_ingestion_ids"] == 7
        assert historical["record_count"] == historical["logical_revision_count"] == 5
        article_a_v1 = next(
            row
            for row in historical["rows"]
            if row["canonical_url"] == "https://example.invalid/history/a"
            and row["article_version"] == 1
        )
        assert article_a_v1["collected_at"] == "2026-12-01 02:00:00"

        invalid = _historical("historical_batch_invalid.jsonl")
        assert invalid.returncode != 0
        assert "invalid historical input" in _output(invalid)
        assert _readback("delta_readback.py", "/data/bronze/historical")["record_count"] == 7

        crashed = _historical(
            "historical_batch_initial.jsonl",
            prefix="crash-retry",
            fail_after_bronze=True,
        )
        assert crashed.returncode != 0
        assert "injected failure after Bronze commit" in _output(crashed)
        retried = _historical("historical_batch_initial.jsonl", prefix="crash-retry")
        assert retried.returncode == 0, _output(retried)
        assert _readback("delta_readback.py", "/data/bronze/crash-retry")["record_count"] == 3
        assert _readback("silver_readback.py", "/data/silver/crash-retry")["record_count"] == 3

        late = _historical("historical_batch_late.jsonl")
        assert late.returncode != 0
        assert "late Silver revision" in _output(late)
        assert _readback("silver_readback.py", "/data/silver/historical")["record_count"] == 5

        _run(
            [
                *COMPOSE,
                "up",
                "-d",
                "redpanda",
                "create-news-raw",
                "create-news-clean",
                "spark-processing",
                "silver-processing",
            ]
        )
        _publish_live(
            "historical_batch_initial.jsonl",
            "historical_batch_incremental.jsonl",
        )
        live_before_duplicate = _wait_for_live_silver(4)
        live_article_a_v1 = next(
            row
            for row in live_before_duplicate["rows"]
            if row["canonical_url"] == "https://example.invalid/history/a"
            and row["article_version"] == 1
        )
        assert live_article_a_v1["collected_at"] == "2026-12-01 02:00:00"

        _publish_live(
            "historical_batch_earlier_duplicate.jsonl",
            "historical_batch_marker.jsonl",
        )
        live = _wait_for_live_silver(5)

        assert live["schema"] == historical["schema"]
        assert live["rows"] == historical["rows"]
    finally:
        _run([*COMPOSE, "down", "-v", "--remove-orphans"], check=False)
