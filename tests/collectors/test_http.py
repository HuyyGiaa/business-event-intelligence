import threading
import time
from datetime import UTC, datetime

import httpx
import pytest

from se363_collectors.http import (
    AccessBlocked,
    ArticleFetcher,
    FetchError,
    HttpFetcher,
    RobotsDenied,
)
from se363_collectors.models import DiscoveredArticle
from se363_collectors.sources import get_source_adapter


def test_fetch_rss_returns_payload_and_sends_declared_user_agent() -> None:
    observed_user_agents: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        observed_user_agents.append(request.headers["user-agent"])
        return httpx.Response(
            200,
            headers={"content-type": "application/rss+xml"},
            content=b"<rss version='2.0'><channel /></rss>",
        )

    fetcher = HttpFetcher(
        user_agent="SE363-Collector/0.1 contact=owner@example.invalid",
        transport=httpx.MockTransport(handler),
    )

    payload = fetcher.fetch_rss("https://example.invalid/feed.rss")

    assert payload == b"<rss version='2.0'><channel /></rss>"
    assert observed_user_agents == ["SE363-Collector/0.1 contact=owner@example.invalid"]


def test_fetch_rss_reports_rate_limit_without_retry_or_bypass() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "60"}, request=request)

    fetcher = HttpFetcher(transport=httpx.MockTransport(handler))

    with pytest.raises(FetchError, match="429.*retry-after=60"):
        fetcher.fetch_rss("https://example.invalid/feed.rss")


def test_fetch_rss_reports_html_challenge_as_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=b"<html><title>Sorry</title><body>challenge</body></html>",
            request=request,
        )

    fetcher = HttpFetcher(transport=httpx.MockTransport(handler))

    with pytest.raises(AccessBlocked, match="expected RSS.*HTML"):
        fetcher.fetch_rss("https://example.invalid/feed.rss")


def _article(url: str) -> DiscoveredArticle:
    return DiscoveredArticle(
        source="worldbank",
        category="vietnamese-press-releases",
        source_item_id="item-1",
        url=url,
        title="Bản tin kinh tế",
        summary="Tóm tắt",
        published_at_raw="Wed, 09 Dec 2026 03:31:17 GMT",
        published_at=datetime(2026, 12, 9, 3, 31, 17, tzinfo=UTC),
    )


def test_article_fetcher_denies_metadata_only_source_before_http() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(500, request=request)

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0,
    )

    with pytest.raises(PermissionError, match="metadata-only"):
        fetcher.fetch_many(
            [_article("https://vnexpress.net/business/example.html")],
            get_source_adapter("vnexpress"),
        )

    assert requests == []


def test_article_fetcher_denies_unapproved_host_and_cross_host_redirect() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /", request=request)
        if request.url.host == "example.invalid":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html>copied</html>",
                request=request,
            )
        return httpx.Response(
            302,
            headers={"location": "https://example.invalid/copied.html"},
            request=request,
        )

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0,
    )
    adapter = get_source_adapter("worldbank")

    with pytest.raises(PermissionError, match="host"):
        fetcher.fetch_many([_article("https://example.invalid/article")], adapter)
    with pytest.raises(PermissionError, match="redirect"):
        fetcher.fetch_many([_article("https://www.worldbank.org/article")], adapter)


def test_article_fetcher_honors_robots_denial() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                text="User-agent: *\nDisallow: /vi/news/",
                request=request,
            )
        raise AssertionError("article request must not occur after robots denial")

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0,
    )

    with pytest.raises(RobotsDenied, match="robots"):
        fetcher.fetch_many(
            [_article("https://www.worldbank.org/vi/news/article")],
            get_source_adapter("worldbank"),
        )


def test_article_fetcher_bounds_concurrency_and_preserves_input_order() -> None:
    active = 0
    maximum_active = 0
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, maximum_active
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /", request=request)
        with lock:
            active += 1
            maximum_active = max(maximum_active, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=f"<html>{request.url.path}</html>",
            request=request,
        )

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=2,
        minimum_interval_seconds=0,
    )
    articles = [
        _article(f"https://www.worldbank.org/vi/news/article-{index}")
        for index in range(4)
    ]

    fetched = fetcher.fetch_many(articles, get_source_adapter("worldbank"))

    assert maximum_active == 2
    assert [item.article.url for item in fetched] == [item.url for item in articles]


def test_article_fetcher_retries_transient_failure_with_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /", request=request)
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, request=request)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html>article</html>",
            request=request,
        )

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0,
        max_attempts=2,
        retry_backoff_seconds=0.25,
        sleeper=sleeps.append,
    )

    fetched = fetcher.fetch_many(
        [_article("https://www.worldbank.org/vi/news/article")],
        get_source_adapter("worldbank"),
    )

    assert len(fetched) == 1
    assert attempts == 2
    assert sleeps == [0.25]


def test_article_fetcher_applies_per_host_minimum_interval() -> None:
    current = [10.0]
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        current[0] += seconds

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /", request=request)
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html>article</html>",
            request=request,
        )

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0.5,
        monotonic=lambda: current[0],
        sleeper=sleep,
    )
    articles = [
        _article("https://www.worldbank.org/vi/news/article-1"),
        _article("https://www.worldbank.org/vi/news/article-2"),
    ]

    fetcher.fetch_many(articles, get_source_adapter("worldbank"))

    assert sleeps == [0.5]


@pytest.mark.parametrize(
    ("headers", "content", "message"),
    [
        ({"content-type": "application/pdf"}, b"not html", "content type"),
        ({"content-type": "text/html"}, b"x" * 101, "maximum response size"),
    ],
)
def test_article_fetcher_rejects_invalid_or_oversized_responses(
    headers: dict[str, str], content: bytes, message: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /", request=request)
        return httpx.Response(200, headers=headers, content=content, request=request)

    fetcher = ArticleFetcher(
        http=HttpFetcher(transport=httpx.MockTransport(handler)),
        max_workers=1,
        minimum_interval_seconds=0,
        maximum_response_bytes=100,
        max_attempts=1,
    )

    with pytest.raises(FetchError, match=message):
        fetcher.fetch_many(
            [_article("https://www.worldbank.org/vi/news/article")],
            get_source_adapter("worldbank"),
        )
