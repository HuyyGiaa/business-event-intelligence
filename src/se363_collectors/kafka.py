"""Contract-valid, acknowledgement-aware publishing to ``news.raw``."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from se363_contracts.semantics import article_id_for

from .bronze import REPOSITORY_ROOT, validate_contract

NEWS_RAW_TOPIC = "news.raw"
NEWS_RAW_SCHEMA_PATH = REPOSITORY_ROOT / "contracts/kafka/news.raw.schema.json"


class KafkaPublishError(RuntimeError):
    """Raised when a record cannot be acknowledged within bounded attempts."""


@dataclass(frozen=True)
class PublishReceipt:
    topic: str
    partition: int
    offset: int


class KafkaTransport(Protocol):
    def send(
        self, *, topic: str, key: bytes, value: bytes, timeout_seconds: float
    ) -> PublishReceipt: ...

    def close(self, timeout_seconds: float) -> None: ...


def build_news_raw_message(record: Mapping[str, Any]) -> dict[str, Any]:
    """Build and validate the logical P0 envelope before wire serialization."""

    article_id = article_id_for(str(record["source"]), str(record["original_url"]))
    message = {"key": article_id, "value": dict(record)}
    validate_contract(NEWS_RAW_SCHEMA_PATH, message)
    return message


class NewsRawProducer:
    def __init__(
        self,
        *,
        transport: KafkaTransport,
        max_attempts: int = 3,
        acknowledgement_timeout_seconds: float = 10.0,
        retry_backoff_seconds: float = 0.5,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if acknowledgement_timeout_seconds <= 0:
            raise ValueError("acknowledgement_timeout_seconds must be positive")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds must not be negative")
        self._transport = transport
        self._max_attempts = max_attempts
        self._acknowledgement_timeout_seconds = acknowledgement_timeout_seconds
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleeper = sleeper

    def publish(self, record: Mapping[str, Any]) -> PublishReceipt:
        message = build_news_raw_message(record)
        key = str(message["key"]).encode("utf-8")
        value = json.dumps(
            message["value"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        last_error: KafkaPublishError | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                return self._transport.send(
                    topic=NEWS_RAW_TOPIC,
                    key=key,
                    value=value,
                    timeout_seconds=self._acknowledgement_timeout_seconds,
                )
            except KafkaPublishError as error:
                last_error = error
                if attempt < self._max_attempts:
                    self._sleeper(self._retry_backoff_seconds)
        raise KafkaPublishError(
            f"news.raw publish failed after {self._max_attempts} attempts: {last_error}"
        ) from last_error

    def close(self) -> None:
        self._transport.close(self._acknowledgement_timeout_seconds)


class ConfluentKafkaTransport:
    """Small synchronous acknowledgement boundary around confluent-kafka."""

    def __init__(self, *, brokers: str, client_id: str = "se363-collector") -> None:
        if not brokers.strip():
            raise ValueError("brokers must not be empty")
        from confluent_kafka import Producer

        self._producer = Producer(
            {
                "bootstrap.servers": brokers,
                "client.id": client_id,
                "acks": "all",
                "enable.idempotence": False,
                "retries": 0,
            }
        )

    def send(
        self, *, topic: str, key: bytes, value: bytes, timeout_seconds: float
    ) -> PublishReceipt:
        outcome: list[PublishReceipt | Exception] = []

        def on_delivery(error: object, message: object) -> None:
            if error is not None:
                outcome.append(KafkaPublishError(str(error)))
                return
            outcome.append(
                PublishReceipt(
                    topic=message.topic(),  # type: ignore[attr-defined]
                    partition=message.partition(),  # type: ignore[attr-defined]
                    offset=message.offset(),  # type: ignore[attr-defined]
                )
            )

        try:
            self._producer.produce(
                topic=topic, key=key, value=value, on_delivery=on_delivery
            )
            pending = self._producer.flush(timeout_seconds)
        except Exception as error:
            raise KafkaPublishError(f"Kafka send failed: {error}") from error
        if pending:
            raise KafkaPublishError(
                f"Kafka acknowledgement timed out with {pending} message(s) pending"
            )
        if not outcome:
            raise KafkaPublishError("Kafka delivery callback was not invoked")
        result = outcome[0]
        if isinstance(result, Exception):
            raise KafkaPublishError(f"Kafka delivery failed: {result}") from result
        return result

    def close(self, timeout_seconds: float) -> None:
        pending = self._producer.flush(timeout_seconds)
        if pending:
            raise KafkaPublishError(
                f"Kafka close timed out with {pending} message(s) pending"
            )
