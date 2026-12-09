"""Bounded archive discovery for permission-approved real news sources."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from se363_contracts.semantics import article_id_for

from .models import DiscoveredArticle
from .runner import PUBLISHER_TIMEZONE, CollectionBounds

WORLD_BANK_SEARCH_URL = "https://webapi.worldbank.org/aemsite/everything/search"


@dataclass(frozen=True)
class ArchiveDiscoveryResult:
    articles: tuple[DiscoveredArticle, ...]
    pages_fetched: int
    skipped_malformed: int


class WorldBankSearchClient:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: float = 20.0,
        max_attempts: int = 3,
        retry_backoff_seconds: float = 1.0,
        sleeper: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds must not be negative")
        self._user_agent = user_agent
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleeper = sleeper
        self._transport = transport

    def fetch_page(self, top: int, skip: int) -> Mapping[str, Any]:
        query = {
            "search": "*",
            "filter": "(contentType eq 'Press Release') and (language eq 'Vietnamese')",
            "count": True,
            "top": top,
            "skip": skip,
            "orderby": "contentDate desc",
        }
        for attempt in range(1, self._max_attempts + 1):
            try:
                with httpx.Client(
                    headers={"user-agent": self._user_agent},
                    timeout=self._timeout_seconds,
                    transport=self._transport,
                ) as client:
                    response = client.post(WORLD_BANK_SEARCH_URL, json=query)
                    response.raise_for_status()
                    payload = response.json()
                break
            except httpx.HTTPStatusError as error:
                if error.response.status_code in {400, 401, 403, 404}:
                    raise RuntimeError(
                        f"World Bank archive request failed: {error}"
                    ) from error
                if attempt == self._max_attempts:
                    raise RuntimeError(
                        f"World Bank archive request failed: {error}"
                    ) from error
                self._sleeper(self._retry_backoff_seconds)
            except httpx.HTTPError as error:
                if attempt == self._max_attempts:
                    raise RuntimeError(
                        f"World Bank archive request failed: {error}"
                    ) from error
                self._sleeper(self._retry_backoff_seconds)
            except ValueError as error:
                raise RuntimeError(
                    f"World Bank archive response is invalid JSON: {error}"
                ) from error
        else:
            raise AssertionError("unreachable")
        if not isinstance(payload, dict):
            raise TypeError("World Bank archive response is not an object")
        return payload


class WorldBankArchiveDiscovery:
    def __init__(self, *, fetch_page: Callable[[int, int], Mapping[str, Any]]) -> None:
        self._fetch_page = fetch_page

    def discover(
        self,
        bounds: CollectionBounds,
        *,
        page_size: int,
        max_pages: int,
    ) -> ArchiveDiscoveryResult:
        if page_size < 1 or max_pages < 1:
            raise ValueError("page_size and max_pages must be positive")
        discovered: list[DiscoveredArticle] = []
        skipped_malformed = 0
        pages_fetched = 0
        for page in range(max_pages):
            payload = self._fetch_page(page_size, page * page_size)
            pages_fetched += 1
            values = payload.get("value")
            if not isinstance(values, list):
                skipped_malformed += 1
                break
            for value in values:
                article = _parse_world_bank_entry(value)
                if article is None:
                    skipped_malformed += 1
                    continue
                local_date = article.published_at.astimezone(PUBLISHER_TIMEZONE).date()
                if bounds.start_date <= local_date <= bounds.end_date:
                    discovered.append(article)
            total = payload.get("@odata.count")
            if len(values) < page_size or (
                isinstance(total, int) and (page + 1) * page_size >= total
            ):
                break
        discovered.sort(
            key=lambda article: (
                article.published_at,
                article_id_for(article.source, article.url),
            )
        )
        return ArchiveDiscoveryResult(
            articles=tuple(discovered[: bounds.max_articles]),
            pages_fetched=pages_fetched,
            skipped_malformed=skipped_malformed,
        )


def _parse_world_bank_entry(value: object) -> DiscoveredArticle | None:
    if not isinstance(value, dict):
        return None
    if value.get("languageCode") != "vi" or value.get("contentType") != "Press Release":
        return None
    url = value.get("publishUrl")
    source_item_id = value.get("guid")
    published_raw = value.get("contentDate")
    title = value.get("title") or value.get("pageTitle")
    if not all(
        isinstance(item, str) and item.strip()
        for item in (url, source_item_id, published_raw, title)
    ):
        return None
    try:
        published_at = datetime.fromisoformat(str(published_raw))
    except ValueError:
        return None
    if published_at.utcoffset() is None:
        return None
    summary = value.get("description")
    return DiscoveredArticle(
        source="worldbank",
        category="vietnamese-press-releases",
        source_item_id=str(source_item_id),
        url=str(url),
        title=str(title),
        summary=str(summary) if isinstance(summary, str) else None,
        published_at_raw=str(published_raw),
        published_at=published_at,
    )
