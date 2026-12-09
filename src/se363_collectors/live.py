"""Live RSS polling and acknowledgement-gated ``news.raw`` publication."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from se363_contracts.semantics import article_id_for, content_hash_for

from .bronze import build_bronze_observation
from .extraction import ExtractionError
from .http import AccessBlocked, ArticleFetcher, FetchError
from .kafka import NEWS_RAW_TOPIC, NewsRawProducer
from .models import DiscoveredArticle
from .rss import parse_rss
from .sources import get_source_adapter
from .state import JsonStateStore


@dataclass(frozen=True)
class LivePollResult:
    examined: int
    published: int
    skipped_acknowledged: int
    failed_extraction: int = 0


class LiveNewsIngestion:
    def __init__(
        self,
        *,
        state: JsonStateStore,
        producer: NewsRawProducer,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._state = state
        self._producer = producer
        self._clock = clock or (lambda: datetime.now(UTC))

    def poll_once(
        self,
        source: str,
        category: str,
        rss_payload: bytes,
        article_loader: Callable[[DiscoveredArticle], str],
        *,
        max_articles: int,
    ) -> LivePollResult:
        if max_articles < 1:
            raise ValueError("max_articles must be positive")
        adapter = get_source_adapter(source)
        adapter.rss_url(category)
        articles = parse_rss(rss_payload, source=source, category=category)
        articles.sort(key=_article_order)
        selected = articles[:max_articles]
        published = 0
        skipped = 0
        for article in selected:
            article_id = article_id_for(article.source, article.url)
            published_at = (
                _utc_iso(article.published_at) if article.published_at else None
            )
            self._state.record_discovery(
                source,
                category,
                article_id,
                published_at,
                metadata_hash=content_hash_for(
                    article.title or "", article.summary or ""
                ),
            )
            extracted = adapter.extract(article_loader(article))
            content_hash = content_hash_for(extracted.title, extracted.content)
            if (
                self._state.publication_status(
                    source, category, article_id, content_hash, NEWS_RAW_TOPIC
                )
                == "ACKNOWLEDGED"
            ):
                skipped += 1
                continue
            reservation = self._state.reserve_observation(
                source,
                category,
                article_id,
                content_hash,
                collected_at=self._clock(),
            )
            prepared = build_bronze_observation(
                discovered=article,
                extracted=extracted,
                ingestion_id=reservation.ingestion_id,
                collected_at=reservation.collected_at,
            )
            self._producer.publish(prepared.record)
            self._state.acknowledge_publication(
                source,
                category,
                article_id,
                content_hash,
                NEWS_RAW_TOPIC,
                published_at,
            )
            published += 1
        return LivePollResult(
            examined=len(selected),
            published=published,
            skipped_acknowledged=skipped,
        )

    def publish_remote(
        self,
        source: str,
        category: str,
        articles: list[DiscoveredArticle] | tuple[DiscoveredArticle, ...],
        fetcher: ArticleFetcher,
    ) -> LivePollResult:
        adapter = get_source_adapter(source)
        for article in articles:
            if article.source != source or article.category != category:
                raise ValueError(
                    "remote article source/category does not match publication"
                )
        fetched = fetcher.fetch_many(articles, adapter)
        published = 0
        skipped = 0
        failed_extraction = 0
        for item in fetched:
            article = item.article
            try:
                extracted = adapter.extract_network(item.html)
            except ExtractionError:
                failed_extraction += 1
                continue
            article_id = article_id_for(article.source, article.url)
            published_at = (
                _utc_iso(article.published_at) if article.published_at else None
            )
            self._state.record_discovery(
                source,
                category,
                article_id,
                published_at,
                metadata_hash=content_hash_for(
                    article.title or "", article.summary or ""
                ),
                processing_disposition="FULL_TEXT_FETCHED",
            )
            content_hash = content_hash_for(extracted.title, extracted.content)
            if (
                self._state.publication_status(
                    source, category, article_id, content_hash, NEWS_RAW_TOPIC
                )
                == "ACKNOWLEDGED"
            ):
                skipped += 1
                continue
            reservation = self._state.reserve_observation(
                source,
                category,
                article_id,
                content_hash,
                collected_at=self._clock(),
            )
            prepared = build_bronze_observation(
                discovered=article,
                extracted=extracted,
                ingestion_id=reservation.ingestion_id,
                collected_at=reservation.collected_at,
                collector_version="0.2.0",
            )
            self._producer.publish(prepared.record)
            self._state.acknowledge_publication(
                source,
                category,
                article_id,
                content_hash,
                NEWS_RAW_TOPIC,
                published_at,
            )
            published += 1
        return LivePollResult(
            examined=len(articles),
            published=published,
            skipped_acknowledged=skipped,
            failed_extraction=failed_extraction,
        )

    def close(self) -> None:
        self._producer.close()


class RetryingRssFetcher:
    def __init__(
        self,
        *,
        fetch: Callable[[str], bytes],
        max_attempts: int = 3,
        retry_backoff_seconds: float = 1.0,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds must not be negative")
        self._fetch = fetch
        self._max_attempts = max_attempts
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleeper = sleeper

    def fetch(self, url: str) -> bytes:
        for attempt in range(1, self._max_attempts + 1):
            try:
                return self._fetch(url)
            except AccessBlocked:
                raise
            except FetchError:
                if attempt == self._max_attempts:
                    raise
                self._sleeper(self._retry_backoff_seconds)
        raise AssertionError("unreachable")


class StopEvent(Protocol):
    def is_set(self) -> bool: ...

    def wait(self, timeout: float) -> bool: ...


class PollingLoop:
    def __init__(
        self,
        *,
        poll_once: Callable[[], None],
        close: Callable[[], None],
        interval_seconds: float,
        stop_event: StopEvent | None = None,
        on_error: Callable[[Exception], None] | None = None,
        max_cycles: int | None = None,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        if max_cycles is not None and max_cycles < 1:
            raise ValueError("max_cycles must be positive when provided")
        self._poll_once = poll_once
        self._close = close
        self._interval_seconds = interval_seconds
        self._stop_event = stop_event or threading.Event()
        self._on_error = on_error
        self._max_cycles = max_cycles

    def run(self) -> None:
        cycles = 0
        try:
            while not self._stop_event.is_set():
                try:
                    self._poll_once()
                except Exception as error:
                    if self._on_error is None:
                        raise
                    self._on_error(error)
                cycles += 1
                if self._max_cycles is not None and cycles >= self._max_cycles:
                    break
                if self._stop_event.is_set():
                    break
                self._stop_event.wait(self._interval_seconds)
        finally:
            self._close()


def _article_order(article: DiscoveredArticle) -> tuple[datetime, str]:
    published_at = article.published_at or datetime.max.replace(tzinfo=UTC)
    return published_at, article_id_for(article.source, article.url)


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
