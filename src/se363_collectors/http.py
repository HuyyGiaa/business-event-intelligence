"""Bounded HTTP access that surfaces blocks instead of bypassing them."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .extraction import FullTextPermissionError, FullTextPolicy, SourceAdapter
from .models import DiscoveredArticle


class FetchError(RuntimeError):
    """Raised when a source request cannot produce the requested payload."""


class AccessBlocked(FetchError):
    """Raised when a source responds with an HTML challenge instead of a feed."""


class RobotsDenied(AccessBlocked):
    """Raised when robots.txt denies an article URL."""


@dataclass(frozen=True)
class FetchedArticle:
    article: DiscoveredArticle
    html: str


class HttpFetcher:
    def __init__(
        self,
        *,
        user_agent: str = "SE363-Collector/0.1",
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.user_agent = user_agent
        self._headers = {"user-agent": user_agent}
        self._timeout = timeout_seconds
        self._transport = transport

    def fetch_rss(self, url: str) -> bytes:
        try:
            with httpx.Client(
                headers=self._headers,
                timeout=self._timeout,
                follow_redirects=True,
                transport=self._transport,
            ) as client:
                response = client.get(url)
        except httpx.HTTPError as error:
            raise FetchError(f"RSS request failed for {url}: {error}") from error

        if response.status_code != 200:
            retry_after = response.headers.get("retry-after")
            suffix = f" retry-after={retry_after}" if retry_after else ""
            raise FetchError(
                f"RSS request returned {response.status_code} for {url};{suffix}"
            )

        content_type = response.headers.get("content-type", "").lower()
        prefix = response.content.lstrip()[:512].lower()
        if (
            "text/html" in content_type
            or prefix.startswith(b"<html")
            or b"<html" in prefix
        ):
            raise AccessBlocked(f"expected RSS but received HTML challenge for {url}")
        if b"<rss" not in prefix and b"<feed" not in prefix:
            raise FetchError(f"response is not an RSS/Atom feed for {url}")
        return response.content

    def fetch_robots(self, url: str) -> str:
        response = self._request(url)
        if response.status_code == 404:
            return "User-agent: *\nAllow: /"
        self._require_success(response, "robots")
        return response.text

    def fetch_html(self, url: str, *, maximum_response_bytes: int) -> tuple[str, str]:
        response = self._request(url)
        self._require_success(response, "article")
        content_type = response.headers.get("content-type", "").lower()
        if (
            "text/html" not in content_type
            and "application/xhtml+xml" not in content_type
        ):
            raise FetchError(f"article response has unsupported content type for {url}")
        if len(response.content) > maximum_response_bytes:
            raise FetchError(
                f"article response exceeds maximum response size for {url}"
            )
        return response.text, str(response.url)

    def _request(self, url: str) -> httpx.Response:
        try:
            with httpx.Client(
                headers=self._headers,
                timeout=self._timeout,
                follow_redirects=True,
                transport=self._transport,
            ) as client:
                return client.get(url)
        except httpx.HTTPError as error:
            raise FetchError(f"request failed for {url}: {error}") from error

    @staticmethod
    def _require_success(response: httpx.Response, resource: str) -> None:
        if response.status_code == 200:
            return
        retry_after = response.headers.get("retry-after")
        suffix = f" retry-after={retry_after}" if retry_after else ""
        error_type = AccessBlocked if response.status_code in {401, 403} else FetchError
        raise error_type(
            f"{resource} request returned {response.status_code} for {response.url};{suffix}"
        )


class ArticleFetcher:
    """Permission-, robots-, rate-, retry-, and concurrency-bounded article fetcher."""

    def __init__(
        self,
        *,
        http: HttpFetcher,
        max_workers: int,
        minimum_interval_seconds: float,
        max_attempts: int = 3,
        retry_backoff_seconds: float = 1.0,
        maximum_response_bytes: int = 2_000_000,
        sleeper: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        if minimum_interval_seconds < 0:
            raise ValueError("minimum_interval_seconds must not be negative")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if maximum_response_bytes < 1:
            raise ValueError("maximum_response_bytes must be positive")
        self._http = http
        self._max_workers = max_workers
        self._minimum_interval_seconds = minimum_interval_seconds
        self._max_attempts = max_attempts
        self._retry_backoff_seconds = retry_backoff_seconds
        self._maximum_response_bytes = maximum_response_bytes
        self._sleeper = sleeper
        self._monotonic = monotonic
        self._robots: dict[str, RobotFileParser] = {}
        self._robots_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._last_started: dict[str, float] = {}

    def fetch_many(
        self,
        articles: Sequence[DiscoveredArticle],
        adapter: SourceAdapter,
    ) -> list[FetchedArticle]:
        if adapter.full_text_policy is FullTextPolicy.METADATA_ONLY:
            raise FullTextPermissionError(
                f"{adapter.source} network full text is metadata-only until permission is verified"
            )
        with ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            return list(
                executor.map(
                    lambda article: self._fetch_one(article, adapter), articles
                )
            )

    def _fetch_one(
        self, article: DiscoveredArticle, adapter: SourceAdapter
    ) -> FetchedArticle:
        host = _approved_host(article.url, adapter.allowed_article_hosts)
        self._require_robots(article.url, host)
        for attempt in range(1, self._max_attempts + 1):
            self._wait_for_rate_slot(host)
            try:
                html, final_url = self._http.fetch_html(
                    article.url,
                    maximum_response_bytes=self._maximum_response_bytes,
                )
                final_host = urlsplit(final_url).hostname or ""
                if final_host.casefold() not in {
                    allowed.casefold() for allowed in adapter.allowed_article_hosts
                }:
                    raise FullTextPermissionError(
                        f"{adapter.source} article redirect left the approved hosts: {final_url}"
                    )
                return FetchedArticle(article=article, html=html)
            except (AccessBlocked, FullTextPermissionError):
                raise
            except FetchError:
                if attempt == self._max_attempts:
                    raise
                self._sleeper(self._retry_backoff_seconds)
        raise AssertionError("unreachable")

    def _require_robots(self, url: str, host: str) -> None:
        with self._robots_lock:
            policy = self._robots.get(host)
            if policy is None:
                robots_url = f"{urlsplit(url).scheme}://{host}/robots.txt"
                policy = RobotFileParser()
                policy.set_url(robots_url)
                policy.parse(self._http.fetch_robots(robots_url).splitlines())
                self._robots[host] = policy
        if not policy.can_fetch(self._http.user_agent, url):
            raise RobotsDenied(f"robots policy denies article URL: {url}")

    def _wait_for_rate_slot(self, host: str) -> None:
        with self._rate_lock:
            now = self._monotonic()
            last_started = self._last_started.get(host)
            if last_started is not None:
                remaining = self._minimum_interval_seconds - (now - last_started)
                if remaining > 0:
                    self._sleeper(remaining)
                    now = self._monotonic()
            self._last_started[host] = now


def _approved_host(url: str, allowed_hosts: tuple[str, ...]) -> str:
    host = urlsplit(url).hostname or ""
    if host.casefold() not in {allowed.casefold() for allowed in allowed_hosts}:
        raise FullTextPermissionError(
            f"article host is not approved for full-text use: {host}"
        )
    return host


class SourceBlocked(AccessBlocked):
    """Raised on 401/403/429 so a crawl task stops instead of retrying past a block."""


class PageNotFound(FetchError):
    """Raised when a public page no longer exists (404/410)."""


class PoliteSession:
    """One reused HTTP client per source task with robots, pacing and bounded retries.

    The session never rotates identity, never retries a 401/403/429 response and
    never follows a redirect outside the profile's allowed hosts.
    """

    def __init__(
        self,
        *,
        user_agent: str,
        allowed_hosts: Sequence[str],
        minimum_interval_seconds: float = 1.0,
        max_attempts: int = 3,
        retry_backoff_seconds: float = 5.0,
        timeout_seconds: float = 20.0,
        maximum_response_bytes: int = 3_000_000,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if minimum_interval_seconds < 0.5:
            raise ValueError("minimum_interval_seconds must be at least 0.5")
        if not 1 <= max_attempts <= 5:
            raise ValueError("max_attempts must be between 1 and 5")
        self.user_agent = user_agent
        self.requests = 0
        self._allowed = {host.casefold() for host in allowed_hosts}
        self._interval = minimum_interval_seconds
        self._max_attempts = max_attempts
        self._backoff = retry_backoff_seconds
        self._maximum_bytes = maximum_response_bytes
        self._sleeper = sleeper
        self._monotonic = monotonic
        self._last: float | None = None
        self._robots: dict[str, RobotFileParser] = {}
        self._client = httpx.Client(
            headers={"user-agent": user_agent},
            timeout=timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteSession:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get_html(self, url: str) -> tuple[str, str]:
        """Fetch one allowed, robots-permitted HTML page; return (text, final URL)."""

        host = (urlsplit(url).hostname or "").casefold()
        if host not in self._allowed:
            raise FullTextPermissionError(f"host is outside the source profile: {host}")
        self._require_robots(url, host)
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = self._paced_get(url)
            except httpx.HTTPError as error:
                if attempt == self._max_attempts:
                    raise FetchError(f"request failed for {url}: {error}") from error
                self._sleeper(self._backoff * attempt)
                continue
            status = response.status_code
            if status in {401, 403, 429}:
                retry_after = response.headers.get("retry-after")
                raise SourceBlocked(
                    f"{status} for {url}" + (f" retry-after={retry_after}" if retry_after else "")
                )
            if status in {404, 410}:
                raise PageNotFound(f"{status} for {url}")
            if status >= 500 and attempt < self._max_attempts:
                self._sleeper(self._backoff * attempt)
                continue
            if status != 200:
                raise FetchError(f"{status} for {url}")
            final_host = (response.url.host or "").casefold()
            if final_host not in self._allowed:
                raise FullTextPermissionError(f"redirect left the source hosts: {response.url}")
            content_type = response.headers.get("content-type", "").lower()
            if "html" not in content_type:
                raise FetchError(f"unexpected content type {content_type!r} for {url}")
            if len(response.content) > self._maximum_bytes:
                raise FetchError(f"response exceeds {self._maximum_bytes} bytes for {url}")
            return response.text, str(response.url)
        raise FetchError(f"retry budget exhausted for {url}")

    def _paced_get(self, url: str) -> httpx.Response:
        if self._last is not None:
            remaining = self._interval - (self._monotonic() - self._last)
            if remaining > 0:
                self._sleeper(remaining)
        self._last = self._monotonic()
        self.requests += 1
        return self._client.get(url)

    def _require_robots(self, url: str, host: str) -> None:
        policy = self._robots.get(host)
        if policy is None:
            robots_url = f"{urlsplit(url).scheme}://{host}/robots.txt"
            response = self._paced_get(robots_url)
            policy = RobotFileParser()
            if response.status_code == 404:
                policy.parse(["User-agent: *", "Allow: /"])
            elif response.status_code != 200:
                raise SourceBlocked(f"robots.txt returned {response.status_code} for {host}")
            else:
                policy.parse(response.text.splitlines())
            self._robots[host] = policy
        if not policy.can_fetch(self.user_agent, url):
            raise RobotsDenied(f"robots policy denies {url}")
