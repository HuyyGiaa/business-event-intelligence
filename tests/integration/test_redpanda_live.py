import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from confluent_kafka import Consumer

from se363_collectors.kafka import (
    ConfluentKafkaTransport,
    NewsRawProducer,
    build_news_raw_message,
)
from se363_collectors.live import LiveNewsIngestion
from se363_collectors.state import JsonStateStore

pytestmark = pytest.mark.skipif(
    os.environ.get("SE363_RUN_REDPANDA_INTEGRATION") != "1",
    reason="set SE363_RUN_REDPANDA_INTEGRATION=1 with local Redpanda running",
)

FIXTURES = Path(__file__).parents[1] / "collectors" / "fixtures"


def _producer(brokers: str) -> NewsRawProducer:
    return NewsRawProducer(
        transport=ConfluentKafkaTransport(brokers=brokers),
        max_attempts=3,
        retry_backoff_seconds=0.1,
    )


def _consume(consumer: Consumer, count: int, timeout_seconds: float = 15) -> list:
    messages = []
    deadline = time.monotonic() + timeout_seconds
    while len(messages) < count and time.monotonic() < deadline:
        message = consumer.poll(0.5)
        if message is None:
            continue
        if message.error():
            raise AssertionError(f"consume failed: {message.error()}")
        messages.append(message)
    assert len(messages) == count
    return messages


def test_synthetic_publish_readback_restart_revision_and_duplicate(
    tmp_path: Path,
) -> None:
    brokers = os.environ.get("SE363_KAFKA_BROKERS", "localhost:19092")
    consumer = Consumer(
        {
            "bootstrap.servers": brokers,
            "group.id": f"se363-smoke-{uuid4()}",
            "auto.offset.reset": "latest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe(["news.raw"])
    consumer.poll(1.0)

    state_path = tmp_path / "state.json"
    payload = (FIXTURES / "sample.rss").read_bytes()
    html = (FIXTURES / "vnexpress_article.html").read_text(encoding="utf-8")
    first_producer = _producer(brokers)
    first = LiveNewsIngestion(
        state=JsonStateStore(state_path),
        producer=first_producer,
        clock=lambda: datetime(2026, 12, 6, 1, 0, tzinfo=UTC),
    )
    try:
        first_result = first.poll_once(
            "vnexpress",
            "kinh-doanh",
            payload,
            lambda _: html,
            max_articles=1,
        )
    finally:
        first.close()

    restarted_producer = _producer(brokers)
    restarted = LiveNewsIngestion(
        state=JsonStateStore(state_path),
        producer=restarted_producer,
        clock=lambda: datetime(2026, 12, 6, 2, 0, tzinfo=UTC),
    )
    try:
        replay_result = restarted.poll_once(
            "vnexpress",
            "kinh-doanh",
            payload,
            lambda _: html,
            max_articles=1,
        )
        revision_result = restarted.poll_once(
            "vnexpress",
            "kinh-doanh",
            payload,
            lambda _: html.replace("Nội dung thứ hai.", "Nội dung revision."),
            max_articles=1,
        )
    finally:
        restarted.close()

    initial_messages = _consume(consumer, 2)
    first_value = json.loads(initial_messages[0].value())
    duplicate_producer = _producer(brokers)
    try:
        duplicate_producer.publish(first_value)
    finally:
        duplicate_producer.close()
    duplicate_message = _consume(consumer, 1)[0]
    all_messages = [*initial_messages, duplicate_message]
    consumer.close()

    values = [json.loads(message.value()) for message in all_messages]
    keys = [message.key().decode("utf-8") for message in all_messages]
    for key, value in zip(keys, values, strict=True):
        assert build_news_raw_message(value)["key"] == key

    final_state = JsonStateStore(state_path)
    assert first_result.published == 1
    assert replay_result.skipped_acknowledged == 1
    assert revision_result.published == 1
    assert len(values) == 3
    assert len({value["ingestion_id"] for value in values}) == 2
    assert len(set(keys)) == 1
    assert final_state.publication_cursor("vnexpress", "kinh-doanh", "news.raw") == {
        "published_at": "2026-12-04T01:00:00Z",
        "article_id": keys[0],
    }
