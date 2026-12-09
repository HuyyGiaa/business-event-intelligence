import copy
import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import pytest
from confluent_kafka import Consumer
from se363_collectors.bronze import validate_contract
from se363_collectors.kafka import ConfluentKafkaTransport, NewsRawProducer

pytestmark = pytest.mark.skipif(
    os.environ.get("SE363_RUN_SILVER_INTEGRATION") != "1",
    reason="set SE363_RUN_SILVER_INTEGRATION=1 with the P3-B Compose stack running",
)

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests/fixtures/news_raw_message.json"
NEWS_CLEAN_SCHEMA = ROOT / "contracts/kafka/news.clean.schema.json"
COMPOSE = [
    "docker",
    "compose",
    "-f",
    "infra/docker/redpanda/docker-compose.yml",
    "-f",
    "infra/docker/spark-processing/docker-compose.yml",
]
SPARK_BASE = [
    "--master",
    "local[1]",
    "--packages",
    "io.delta:delta-spark_2.12:3.3.2,org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.10",
    "--conf",
    "spark.jars.ivy=/opt/spark/ivy",
]
SILVER_READBACK = [
    *COMPOSE,
    "run",
    "--rm",
    "--no-deps",
    "--entrypoint",
    "/opt/spark/bin/spark-submit",
    "spark-processing",
    *SPARK_BASE,
    "/opt/se363/src/se363_data_platform/streaming/silver_readback.py",
    "--table-path",
    "/data/silver/articles",
]
BRONZE_READBACK = [
    *COMPOSE,
    "run",
    "--rm",
    "--no-deps",
    "--entrypoint",
    "/opt/spark/bin/spark-submit",
    "spark-processing",
    *SPARK_BASE[:2],
    "--packages",
    "io.delta:delta-spark_2.12:3.3.2",
    "--conf",
    "spark.jars.ivy=/opt/spark/ivy",
    "/opt/se363/src/se363_data_platform/streaming/delta_readback.py",
    "--table-path",
    "/data/bronze/news_articles",
]


def _base() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["value"]


def _record(base: dict, **changes: object) -> dict:
    record = copy.deepcopy(base)
    record.update(changes)
    return record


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


def _summary(command: list[str], expected_count: int, timeout_seconds: float = 90) -> dict:
    deadline = time.monotonic() + timeout_seconds
    last_error = f"expected {expected_count} records"
    while time.monotonic() < deadline:
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
            if lines:
                summary = json.loads(lines[-1])
                if summary["record_count"] == expected_count:
                    return summary
                last_error = f"expected {expected_count}, received {summary['record_count']}"
        else:
            last_error = (result.stdout + result.stderr)[-3000:]
        time.sleep(1)
    raise AssertionError(last_error)


def _consume(consumer: Consumer, count: int, timeout_seconds: float = 45) -> list[dict]:
    values = []
    deadline = time.monotonic() + timeout_seconds
    while len(values) < count and time.monotonic() < deadline:
        message = consumer.poll(0.5)
        if message is None:
            continue
        if message.error():
            raise AssertionError(str(message.error()))
        key = message.key().decode("utf-8")
        value = json.loads(message.value())
        validate_contract(NEWS_CLEAN_SCHEMA, {"key": key, "value": value})
        assert value["article_id"] == key
        values.append(value)
    assert len(values) == count
    return values


def _assert_no_message(consumer: Consumer, timeout_seconds: float = 3) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        message = consumer.poll(0.25)
        if message is not None and not message.error():
            raise AssertionError(f"unexpected news.clean message: {message.value()!r}")


def test_bronze_to_silver_and_news_clean_smoke() -> None:
    consumer = Consumer(
        {
            "bootstrap.servers": "localhost:19092",
            "group.id": f"se363-silver-smoke-{uuid4()}",
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe(["news.clean"])
    consumer.poll(1)
    base = _base()
    duplicate = _record(
        base,
        ingestion_id="obs-silver-duplicate",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T04:00:01Z",
    )
    revision = _record(
        base,
        ingestion_id="obs-silver-revision",
        raw_content="Nội dung synthetic revision thứ hai.",
        content_hash="d" * 64,
        published_at_raw=None,
        collected_at="2026-12-05T05:00:00Z",
        ingestion_timestamp="2026-12-05T05:00:01Z",
    )
    invalid_timestamp = _record(
        base,
        ingestion_id="obs-invalid-timestamp",
        source="synthetic-b",
        source_item_id="source-b",
        original_url="https://example.invalid/business/source-b",
        raw_content="Nội dung tiếng Việt có timestamp không hợp lệ.",
        content_hash="e" * 64,
        published_at_raw="not-a-timestamp",
    )
    offset_timestamp = _record(
        base,
        ingestion_id="obs-offset-timestamp",
        source="synthetic-c",
        source_item_id="source-c",
        original_url="https://example.invalid/business/source-c",
        raw_content="Nội dung tiếng Việt có timezone offset.",
        content_hash="f" * 64,
        published_at_raw="2026-12-05T23:30:00-05:00",
    )
    ineligible = _record(
        base,
        ingestion_id="obs-ineligible",
        source="synthetic-d",
        source_item_id="source-d",
        original_url="https://example.invalid/business/source-d",
        raw_title="Company signs agreement",
        raw_content="The company signed an agreement today.",
        content_hash="1" * 64,
    )

    try:
        _publish(base, duplicate, revision, invalid_timestamp, offset_timestamp, ineligible)
        initial = _summary(SILVER_READBACK, 5)
        initial_messages = _consume(consumer, 4)

        assert initial["logical_revision_count"] == 5
        article_rows = [row for row in initial["rows"] if row["source"] == "synthetic"]
        assert [row["article_version"] for row in article_rows] == [1, 2]
        assert article_rows[1]["published_at"] is None
        assert article_rows[1]["published_date"] is None
        invalid_time_row = next(row for row in initial["rows"] if row["source"] == "synthetic-b")
        assert invalid_time_row["published_at"] is None
        assert invalid_time_row["published_date"] is None
        offset_row = next(row for row in initial["rows"] if row["source"] == "synthetic-c")
        assert offset_row["published_at"] == "2026-12-06 04:30:00"
        assert offset_row["published_date"] == "2026-12-06"
        assert (
            next(row for row in initial["rows"] if row["source"] == "synthetic-d")[
                "processing_status"
            ]
            == "INVALID"
        )
        assert all(value["processing_status"] != "INVALID" for value in initial_messages)

        subprocess.run(
            [*COMPOSE, "restart", "silver-processing"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        earlier_duplicate = _record(
            base,
            ingestion_id="obs-silver-earlier-duplicate",
            collected_at="2026-12-05T02:00:00Z",
            ingestion_timestamp="2026-12-05T06:00:01Z",
        )
        third_revision = _record(
            base,
            ingestion_id="obs-silver-revision-3",
            raw_content="Nội dung synthetic revision thứ ba.",
            content_hash="2" * 64,
            collected_at="2026-12-05T07:00:00Z",
            ingestion_timestamp="2026-12-05T07:00:01Z",
        )
        _publish(earlier_duplicate, third_revision)
        resumed = _summary(SILVER_READBACK, 6)
        resumed_message = _consume(consumer, 1)[0]
        assert resumed_message["article_version"] == 3
        resumed_article_rows = [row for row in resumed["rows"] if row["source"] == "synthetic"]
        assert len(resumed_article_rows) == 3
        assert resumed_article_rows[0]["collected_at"] == "2026-12-05 03:00:00"
        _assert_no_message(consumer)

        subprocess.run(
            [*COMPOSE, "stop", "silver-processing"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        crash_article = _record(
            base,
            ingestion_id="obs-post-commit-crash",
            source="synthetic-e",
            source_item_id="source-e",
            original_url="https://example.invalid/business/source-e",
            raw_content="Nội dung tiếng Việt phục hồi sau crash.",
            content_hash="3" * 64,
            collected_at="2026-12-05T08:00:00Z",
            ingestion_timestamp="2026-12-05T08:00:01Z",
        )
        _publish(crash_article)
        _summary(BRONZE_READBACK, 9)
        injected = subprocess.run(
            [
                *COMPOSE,
                "run",
                "--rm",
                "--no-deps",
                "--entrypoint",
                "/opt/spark/bin/spark-submit",
                "spark-processing",
                *SPARK_BASE,
                "/opt/se363/src/se363_data_platform/streaming/silver_app.py",
                "--brokers",
                "redpanda:9092",
                "--bronze-path",
                "/data/bronze/news_articles",
                "--silver-path",
                "/data/silver/articles",
                "--publication-state-path",
                "/data/state/news_clean_publications",
                "--checkpoint-path",
                "/data/checkpoints/bronze_to_silver_crash_smoke",
                "--available-now",
                "--fail-after-silver-commit",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert injected.returncode != 0
        assert "injected failure after Silver" in injected.stdout + injected.stderr
        committed_after_crash = _summary(SILVER_READBACK, 7)
        assert any(row["source"] == "synthetic-e" for row in committed_after_crash["rows"])
        _assert_no_message(consumer)

        subprocess.run(
            [*COMPOSE, "start", "silver-processing"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        recovered = _consume(consumer, 1)[0]
        assert recovered["source"] == "synthetic-e"
        assert recovered["article_version"] == 1
        assert _summary(SILVER_READBACK, 7)["logical_revision_count"] == 7
    finally:
        consumer.close()
