"""Bounded historical discovery and fixture-based collection runner."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from se363_contracts.semantics import article_id_for, canonicalize_url, content_hash_for

from .bronze import build_bronze_observation
from .extraction import ExtractionError
from .http import ArticleFetcher
from .models import DiscoveredArticle
from .output import JsonlSink
from .rss import parse_rss
from .sources import get_source_adapter
from .state import JsonStateStore

PUBLISHER_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


@dataclass(frozen=True)
class CollectionBounds:
    start_date: date
    end_date: date
    max_articles: int

    def __post_init__(self) -> None:
        if self.start_date > self.end_date:
            raise ValueError("start_date must not be after end_date")
        if self.max_articles < 1:
            raise ValueError("max_articles must be positive")


@dataclass(frozen=True)
class CollectionResult:
    emitted: int
    skipped_committed: int
    skipped_missing_timestamp: int


@dataclass(frozen=True)
class RemoteCollectionResult:
    emitted: int
    skipped_committed: int
    failed_extraction: int


class HistoricalCollector:
    def __init__(
        self,
        *,
        state: JsonStateStore,
        sink: JsonlSink | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._state = state
        self._sink = sink
        self._clock = clock or (lambda: datetime.now(UTC))

    def discover(
        self,
        source: str,
        category: str,
        rss_payload: bytes,
        bounds: CollectionBounds,
    ) -> list[dict[str, object]]:
        selected, _ = self._bounded_articles(source, category, rss_payload, bounds)
        discoveries: list[dict[str, object]] = []
        for article in selected:
            article_id = article_id_for(article.source, article.url)
            metadata_hash = content_hash_for(article.title or "", article.summary or "")
            was_discovered = self._state.was_discovered(source, category, article_id)
            if (
                self._state.discovery_hash(source, category, article_id)
                == metadata_hash
            ):
                continue
            disposition = (
                "METADATA_CHANGED" if was_discovered else "DISCOVERED_METADATA_ONLY"
            )
            published_at = (
                _utc_iso(article.published_at) if article.published_at else None
            )
            self._state.record_discovery(
                source,
                category,
                article_id,
                published_at,
                metadata_hash=metadata_hash,
                processing_disposition=disposition,
            )
            discoveries.append(_discovery_record(article, article_id, disposition))
        return discoveries

    def collect_fixtures(
        self,
        source: str,
        category: str,
        rss_payload: bytes,
        article_loader: Callable[[DiscoveredArticle], str],
        bounds: CollectionBounds,
    ) -> CollectionResult:
        adapter = get_source_adapter(source)
        if self._sink is None:
            raise ValueError("fixture collection requires a Bronze output sink")
        adapter.rss_url(category)
        selected, missing_timestamp = self._bounded_articles(
            source, category, rss_payload, bounds
        )
        emitted = 0
        skipped_committed = 0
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
                self._state.observation_status(
                    source, category, article_id, content_hash
                )
                == "COMMITTED"
            ):
                skipped_committed += 1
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
            self._sink.write(prepared.record)
            self._state.commit_observation(source, category, article_id, content_hash)
            emitted += 1
        return CollectionResult(
            emitted=emitted,
            skipped_committed=skipped_committed,
            skipped_missing_timestamp=missing_timestamp,
        )

    def collect_remote(
        self,
        source: str,
        category: str,
        articles: list[DiscoveredArticle] | tuple[DiscoveredArticle, ...],
        fetcher: ArticleFetcher,
    ) -> RemoteCollectionResult:
        adapter = get_source_adapter(source)
        if self._sink is None:
            raise ValueError("remote collection requires a Bronze output sink")
        for article in articles:
            if article.source != source or article.category != category:
                raise ValueError(
                    "remote article source/category does not match collection"
                )
        fetched = fetcher.fetch_many(articles, adapter)
        emitted = 0
        skipped_committed = 0
        failed_extraction = 0
        for item in fetched:
            article = item.article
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
            try:
                extracted = adapter.extract_network(item.html)
            except ExtractionError:
                failed_extraction += 1
                continue
            content_hash = content_hash_for(extracted.title, extracted.content)
            if (
                self._state.observation_status(
                    source, category, article_id, content_hash
                )
                == "COMMITTED"
            ):
                skipped_committed += 1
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
            self._sink.write(prepared.record)
            self._state.commit_observation(source, category, article_id, content_hash)
            emitted += 1
        return RemoteCollectionResult(
            emitted=emitted,
            skipped_committed=skipped_committed,
            failed_extraction=failed_extraction,
        )

    @staticmethod
    def _bounded_articles(
        source: str,
        category: str,
        rss_payload: bytes,
        bounds: CollectionBounds,
    ) -> tuple[list[DiscoveredArticle], int]:
        adapter = get_source_adapter(source)
        adapter.rss_url(category)
        parsed = parse_rss(rss_payload, source=source, category=category)
        missing_timestamp = sum(article.published_at is None for article in parsed)
        selected = [
            article
            for article in parsed
            if article.published_at is not None
            and bounds.start_date
            <= article.published_at.astimezone(PUBLISHER_TIMEZONE).date()
            <= bounds.end_date
        ]
        selected.sort(
            key=lambda article: (
                article.published_at,
                article_id_for(article.source, article.url),
            )
        )
        return selected[: bounds.max_articles], missing_timestamp


def _discovery_record(
    article: DiscoveredArticle, article_id: str, disposition: str
) -> dict[str, object]:
    return {
        "source": article.source,
        "category": article.category,
        "source_item_id": article.source_item_id,
        "article_id": article_id,
        "original_url": article.url,
        "canonical_url": canonicalize_url(article.url),
        "title": article.title,
        "summary": article.summary,
        "published_at_raw": article.published_at_raw,
        "published_at": _utc_iso(article.published_at)
        if article.published_at
        else None,
        "rights_scope": "METADATA_DISCOVERY_ONLY",
        "processing_disposition": disposition,
    }


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
