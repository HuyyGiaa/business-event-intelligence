import httpx
import pytest

from se363_collectors.http import AccessBlocked, FetchError, HttpFetcher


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
