import json
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from se363_collectors.http import FetchError
from se363_collectors.kafka import (
    KafkaPublishError,
    NewsRawProducer,
    PublishReceipt,
)
from se363_collectors.live import LiveNewsIngestion, PollingLoop, RetryingRssFetcher
from se363_collectors.state import JsonStateStore

FIXTURES = Path(__file__).parent / "fixtures"


class RecordingTransport:
    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[tuple[str, bytes, bytes]] = []
        self.closed = False

    def send(
        self, *, topic: str, key: bytes, value: bytes, timeout_seconds: float
    ) -> PublishReceipt:
        self.calls.append((topic, key, value))
        if len(self.calls) <= self.failures:
            raise KafkaPublishError("broker unavailable")
        return PublishReceipt(topic=topic, partition=0, offset=len(self.calls) - 1)

    def close(self, timeout_seconds: float) -> None:
        self.closed = True


def _producer(transport: RecordingTransport, attempts: int = 1) -> NewsRawProducer:
    return NewsRawProducer(
        transport=transport,
        max_attempts=attempts,
        retry_backoff_seconds=0,
    )


def _html(_: object) -> str:
    return (FIXTURES / "vnexpress_article.html").read_text(encoding="utf-8")


def test_live_poll_publishes_new_observations_then_skips_acknowledged_replay(
    tmp_path: Path,
) -> None:
    transport = RecordingTransport()
    state = JsonStateStore(tmp_path / "state.json")
    ingestion = LiveNewsIngestion(
        state=state,
        producer=_producer(transport),
        clock=lambda: datetime(2026, 12, 6, 1, 0, tzinfo=UTC),
    )
    payload = (FIXTURES / "sample.rss").read_bytes()

    first = ingestion.poll_once(
        "vnexpress", "kinh-doanh", payload, _html, max_articles=10
    )
    replay = ingestion.poll_once(
        "vnexpress", "kinh-doanh", payload, _html, max_articles=10
    )

    assert first.published == 2
    assert replay.published == 0
    assert replay.skipped_acknowledged == 2
    assert len(transport.calls) == 2
    assert state.publication_cursor("vnexpress", "kinh-doanh", "news.raw") == {
        "published_at": "2026-12-05T03:30:00Z",
        "article_id": "b6ba0909f253baa69bb6fcf40d95c6615c0c797b5347c111ec6629a3753eb625",
    }


def test_live_revision_uses_same_article_key_and_new_ingestion_id(
    tmp_path: Path,
) -> None:
    transport = RecordingTransport()
    ingestion = LiveNewsIngestion(
        state=JsonStateStore(tmp_path / "state.json"),
        producer=_producer(transport),
        clock=lambda: datetime(2026, 12, 6, 1, 0, tzinfo=UTC),
    )
    payload = (FIXTURES / "sample.rss").read_bytes()
    one_article = 1

    ingestion.poll_once(
        "vnexpress", "kinh-doanh", payload, _html, max_articles=one_article
    )

    def revised(_: object) -> str:
        return _html(None).replace("Nội dung thứ hai.", "Nội dung revision.")

    ingestion.poll_once(
        "vnexpress", "kinh-doanh", payload, revised, max_articles=one_article
    )

    first = json.loads(transport.calls[0][2])
    second = json.loads(transport.calls[1][2])
    assert transport.calls[0][1] == transport.calls[1][1]
    assert first["ingestion_id"] != second["ingestion_id"]
    assert first["content_hash"] != second["content_hash"]


def test_broker_failure_does_not_acknowledge_and_restart_reuses_observation(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "state.json"
    failing_transport = RecordingTransport(failures=1)
    failed = LiveNewsIngestion(
        state=JsonStateStore(state_path),
        producer=_producer(failing_transport),
        clock=lambda: datetime(2026, 12, 6, 1, 0, tzinfo=UTC),
    )
    payload = (FIXTURES / "sample.rss").read_bytes()

    with pytest.raises(KafkaPublishError, match="after 1 attempts"):
        failed.poll_once("vnexpress", "kinh-doanh", payload, _html, max_articles=1)

    failed_record = json.loads(failing_transport.calls[0][2])
    state_after_failure = JsonStateStore(state_path)
    assert (
        state_after_failure.publication_status(
            "vnexpress",
            "kinh-doanh",
            "4918205b16bd2b37f4eacd43584d5630eec70d2c90e9e508d27304e9d393eefe",
            failed_record["content_hash"],
            "news.raw",
        )
        is None
    )

    success_transport = RecordingTransport()
    restarted = LiveNewsIngestion(
        state=state_after_failure,
        producer=_producer(success_transport),
        clock=lambda: datetime(2026, 12, 6, 2, 0, tzinfo=UTC),
    )
    restarted.poll_once("vnexpress", "kinh-doanh", payload, _html, max_articles=1)

    restarted_record = json.loads(success_transport.calls[0][2])
    assert restarted_record["ingestion_id"] == failed_record["ingestion_id"]
    assert restarted_record["collected_at"] == "2026-12-06T01:00:00Z"


def test_polling_loop_stops_gracefully_and_closes_resources() -> None:
    stop_event = threading.Event()
    calls: list[str] = []

    def poll_once() -> None:
        calls.append("poll")
        stop_event.set()

    loop = PollingLoop(
        poll_once=poll_once,
        close=lambda: calls.append("close"),
        interval_seconds=60,
        stop_event=stop_event,
    )

    loop.run()

    assert calls == ["poll", "close"]


def test_rss_fetch_retry_is_bounded() -> None:
    attempts: list[str] = []

    def fetch(url: str) -> bytes:
        attempts.append(url)
        if len(attempts) < 3:
            raise FetchError("temporary failure")
        return b"<rss />"

    fetcher = RetryingRssFetcher(fetch=fetch, max_attempts=3, retry_backoff_seconds=0)

    assert fetcher.fetch("https://example.invalid/feed.rss") == b"<rss />"
    assert len(attempts) == 3


def test_polling_loop_can_run_a_bounded_number_of_cycles() -> None:
    calls: list[str] = []
    loop = PollingLoop(
        poll_once=lambda: calls.append("poll"),
        close=lambda: calls.append("close"),
        interval_seconds=0.001,
        max_cycles=2,
    )

    loop.run()

    assert calls == ["poll", "poll", "close"]
