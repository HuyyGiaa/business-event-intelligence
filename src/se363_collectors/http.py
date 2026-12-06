"""Bounded HTTP access that surfaces blocks instead of bypassing them."""

from __future__ import annotations

import httpx


class FetchError(RuntimeError):
    """Raised when a source request cannot produce the requested payload."""


class AccessBlocked(FetchError):
    """Raised when a source responds with an HTML challenge instead of a feed."""


class HttpFetcher:
    def __init__(
        self,
        *,
        user_agent: str = "SE363-Collector/0.1",
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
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
