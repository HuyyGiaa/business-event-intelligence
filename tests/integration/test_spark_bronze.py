import copy
import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from se363_collectors.kafka import (
    NEWS_RAW_TOPIC,
    ConfluentKafkaTransport,
    NewsRawProducer,
    build_news_raw_message,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("SE363_RUN_SPARK_INTEGRATION") != "1",
    reason="set SE363_RUN_SPARK_INTEGRATION=1 with the P3-A Compose stack running",
)

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests/fixtures/news_raw_message.json"
COMPOSE = [
    "docker",
    "compose",
    "-f",
    "infra/docker/redpanda/docker-compose.yml",
    "-f",
    "infra/docker/spark-processing/docker-compose.yml",
]
READBACK = [
    *COMPOSE,
    "run",
    "--rm",
    "--no-deps",
    "--entrypoint",
    "/opt/spark/bin/spark-submit",
    "spark-processing",
    "--master",
    "local[1]",
    "--packages",
    "io.delta:delta-spark_2.12:3.3.2",
    "--conf",
    "spark.jars.ivy=/opt/spark/ivy",
    "/opt/se363/src/se363_data_platform/streaming/delta_readback.py",
    "--table-path",
    "/data/bronze/news_articles",
]
BRONZE_FIELD_NAMES = [
    "ingestion_id",
    "source",
    "source_item_id",
    "original_url",
    "raw_title",
    "raw_content",
    "raw_html",
    "raw_object_uri",
    "published_at_raw",
    "collected_at",
    "content_hash",
    "collector_version",
    "schema_version",
    "ingestion_timestamp",
]


def _observations() -> tuple[dict, dict, dict]:
    first = json.loads(FIXTURE.read_text(encoding="utf-8"))["value"]
    revision = copy.deepcopy(first)
    revision.update(
        {
            "ingestion_id": "obs-live-003",
            "raw_content": "Dữ liệu synthetic revision thứ hai.",
            "content_hash": "d" * 64,
            "collected_at": "2026-12-05T04:00:00Z",
            "ingestion_timestamp": "2026-12-05T04:00:01Z",
        }
    )
    after_restart = copy.deepcopy(first)
    after_restart.update(
        {
            "ingestion_id": "obs-live-004",
            "raw_content": "Observation synthetic sau restart.",
            "content_hash": "e" * 64,
            "collected_at": "2026-12-05T05:00:00Z",
            "ingestion_timestamp": "2026-12-05T05:00:01Z",
        }
    )
    return first, revision, after_restart


def _publish(*records: dict) -> None:
    producer = NewsRawProducer(
        transport=ConfluentKafkaTransport(brokers="localhost:19092"),
        retry_backoff_seconds=0.1,
    )
    try:
        for record in records:
            producer.publish(record)
    finally:
        producer.close()


def _publish_invalid(record: dict) -> None:
    invalid = copy.deepcopy(record)
    invalid["ingestion_id"] = "obs-invalid-001"
    invalid["raw_content"] = None
    invalid["raw_html"] = None
    invalid["raw_object_uri"] = None
    message = build_news_raw_message(record)
    transport = ConfluentKafkaTransport(
        brokers="localhost:19092",
        client_id="se363-negative-smoke",
    )
    try:
        transport.send(
            topic=NEWS_RAW_TOPIC,
            key=message["key"].encode("utf-8"),
            value=json.dumps(invalid, ensure_ascii=False).encode("utf-8"),
            timeout_seconds=10,
        )
    finally:
        transport.close(10)


def _readback(expected_count: int, timeout_seconds: float = 45) -> dict:
    deadline = time.monotonic() + timeout_seconds
    last_error = "Delta table was not readable"
    while time.monotonic() < deadline:
        result = subprocess.run(
            READBACK,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            json_lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
            if json_lines:
                summary = json.loads(json_lines[-1])
                if summary["record_count"] == expected_count:
                    return summary
                last_error = f"expected {expected_count}, received {summary['record_count']}"
        else:
            last_error = result.stderr[-2000:]
        time.sleep(1)
    raise AssertionError(last_error)


def _spark_container_id() -> str:
    result = subprocess.run(
        [*COMPOSE, "ps", "-q", "spark-processing"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    container_id = result.stdout.strip()
    assert container_id, "spark-processing container was not found"
    return container_id


def _wait_for_spark_failure(timeout_seconds: float = 60) -> None:
    container_id = _spark_container_id()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        result = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{.State.Status}} {{.State.ExitCode}}",
                container_id,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        status, exit_code = result.stdout.strip().split()
        if status == "exited":
            assert int(exit_code) != 0
            return
        time.sleep(1)
    raise AssertionError("spark-processing did not fail on the invalid payload")


def _spark_logs() -> str:
    result = subprocess.run(
        [*COMPOSE, "logs", "--no-color", "spark-processing"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout + result.stderr


def test_redpanda_to_delta_smoke() -> None:
    first, revision, after_restart = _observations()
    assert build_news_raw_message(first)["key"] == build_news_raw_message(revision)["key"]

    _publish(first, first, revision)
    before_restart = _readback(2)

    assert before_restart["distinct_ingestion_ids"] == 2
    assert [row["ingestion_id"] for row in before_restart["rows"]] == [
        "obs-live-002",
        "obs-live-003",
    ]
    assert [field["name"] for field in before_restart["schema"]] == BRONZE_FIELD_NAMES
    assert before_restart["schema"][0] == {
        "name": "ingestion_id",
        "nullable": False,
        "type": "string",
    }

    subprocess.run(
        [*COMPOSE, "restart", "spark-processing"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    _publish(after_restart, first)
    after_resume = _readback(3)

    assert after_resume["distinct_ingestion_ids"] == 3
    assert [row["ingestion_id"] for row in after_resume["rows"]] == [
        "obs-live-002",
        "obs-live-003",
        "obs-live-004",
    ]

    _publish_invalid(first)
    _wait_for_spark_failure()
    after_invalid = _readback(3)
    assert [row["ingestion_id"] for row in after_invalid["rows"]] == [
        "obs-live-002",
        "obs-live-003",
        "obs-live-004",
    ]
    first_failure_logs = _spark_logs()
    assert "invalid Bronze batch_id=" in first_failure_logs
    assert "news.raw:0@" in first_failure_logs

    subprocess.run(
        [*COMPOSE, "restart", "spark-processing"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    _wait_for_spark_failure()
    assert _spark_logs().count("invalid Bronze batch_id=") >= 2
