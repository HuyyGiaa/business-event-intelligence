import copy
import json
from pathlib import Path

import pytest
from jsonschema import ValidationError

from se363_collectors.kafka import (
    ConfluentKafkaTransport,
    KafkaPublishError,
    NewsRawProducer,
    PublishReceipt,
    build_news_raw_message,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"


def _bronze_record() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["value"]


class RecordingTransport:
    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[tuple[str, bytes, bytes]] = []

    def send(
        self, *, topic: str, key: bytes, value: bytes, timeout_seconds: float
    ) -> PublishReceipt:
        self.calls.append((topic, key, value))
        if len(self.calls) <= self.failures:
            raise KafkaPublishError("broker unavailable")
        return PublishReceipt(topic=topic, partition=0, offset=len(self.calls) - 1)

    def close(self, timeout_seconds: float) -> None:
        return None


def test_news_raw_message_uses_article_id_and_validates_p0_contract() -> None:
    message = build_news_raw_message(_bronze_record())

    assert (
        message["key"]
        == "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851"
    )
    assert message["value"]["ingestion_id"] == "obs-live-002"


def test_article_revisions_keep_one_kafka_key_but_distinct_observations() -> None:
    original = _bronze_record()
    revised = copy.deepcopy(original)
    revised["ingestion_id"] = "obs-live-003"
    revised["raw_content"] = "Nội dung revision hợp lệ."
    revised["content_hash"] = "d" * 64

    first = build_news_raw_message(original)
    second = build_news_raw_message(revised)

    assert first["key"] == second["key"]
    assert first["value"]["ingestion_id"] != second["value"]["ingestion_id"]


def test_metadata_only_record_is_rejected_before_publish() -> None:
    metadata_only = _bronze_record()
    metadata_only["raw_content"] = None

    with pytest.raises(ValidationError):
        build_news_raw_message(metadata_only)


def test_producer_retries_bounded_failures_and_serializes_only_bronze_value() -> None:
    transport = RecordingTransport(failures=2)
    producer = NewsRawProducer(
        transport=transport,
        max_attempts=3,
        retry_backoff_seconds=0,
    )

    receipt = producer.publish(_bronze_record())

    assert receipt.offset == 2
    assert len(transport.calls) == 3
    topic, key, value = transport.calls[-1]
    assert topic == "news.raw"
    assert key.decode() == (
        "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851"
    )
    assert json.loads(value)["ingestion_id"] == "obs-live-002"
    assert "key" not in json.loads(value)


def test_producer_reports_broker_unavailable_after_maximum_attempts() -> None:
    transport = RecordingTransport(failures=3)
    producer = NewsRawProducer(
        transport=transport,
        max_attempts=2,
        retry_backoff_seconds=0,
    )

    with pytest.raises(KafkaPublishError, match="after 2 attempts"):
        producer.publish(_bronze_record())

    assert len(transport.calls) == 2


def test_confluent_transport_configuration_is_accepted_by_librdkafka() -> None:
    transport = ConfluentKafkaTransport(brokers="127.0.0.1:1")

    transport.close(timeout_seconds=0.01)
