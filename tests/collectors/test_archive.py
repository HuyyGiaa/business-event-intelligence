from datetime import date

import httpx

from se363_collectors.archive import WorldBankArchiveDiscovery, WorldBankSearchClient
from se363_collectors.runner import CollectionBounds


def _entry(
    guid: str, day: int, title: str = "Tin kinh tế Việt Nam"
) -> dict[str, object]:
    return {
        "guid": guid,
        "publishUrl": f"https://www.worldbank.org/vi/news/press-release/2026/12/{day:02d}/{guid}",
        "title": title,
        "description": "Thông tin kinh tế và doanh nghiệp Việt Nam.",
        "contentDate": f"2026-12-{day:02d}T03:31:17Z",
        "languageCode": "vi",
        "contentType": "Press Release",
    }


def test_worldbank_archive_is_paged_bounded_and_deterministic() -> None:
    calls: list[tuple[int, int]] = []
    pages = {
        0: {"@odata.count": 4, "value": [_entry("late", 9), _entry("middle", 8)]},
        2: {
            "@odata.count": 4,
            "value": [_entry("early", 7), _entry("outside", 6)],
        },
    }

    def fetch_page(top: int, skip: int) -> dict[str, object]:
        calls.append((top, skip))
        return pages[skip]

    result = WorldBankArchiveDiscovery(fetch_page=fetch_page).discover(
        CollectionBounds(date(2026, 12, 7), date(2026, 12, 9), 2),
        page_size=2,
        max_pages=2,
    )

    assert calls == [(2, 0), (2, 2)]
    assert [article.source_item_id for article in result.articles] == [
        "early",
        "middle",
    ]
    assert result.pages_fetched == 2
    assert result.skipped_malformed == 0


def test_worldbank_archive_skips_malformed_or_non_vietnamese_records() -> None:
    payload = {
        "@odata.count": 3,
        "value": [
            _entry("valid", 8),
            {**_entry("english", 8), "languageCode": "en"},
            {**_entry("missing-url", 8), "publishUrl": None},
        ],
    }

    result = WorldBankArchiveDiscovery(fetch_page=lambda _top, _skip: payload).discover(
        CollectionBounds(date(2026, 12, 1), date(2026, 12, 9), 10),
        page_size=10,
        max_pages=1,
    )

    assert [article.source_item_id for article in result.articles] == ["valid"]
    assert result.skipped_malformed == 2


def test_worldbank_archive_rejects_unbounded_page_configuration() -> None:
    discovery = WorldBankArchiveDiscovery(fetch_page=lambda _top, _skip: {})
    bounds = CollectionBounds(date(2026, 12, 1), date(2026, 12, 9), 10)

    for page_size, max_pages in ((0, 1), (10, 0)):
        try:
            discovery.discover(bounds, page_size=page_size, max_pages=max_pages)
        except ValueError as error:
            assert "positive" in str(error)
        else:
            raise AssertionError("unbounded archive configuration was accepted")


def test_worldbank_search_retries_transient_failure_with_bounded_backoff() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json={"value": []}, request=request)

    client = WorldBankSearchClient(
        user_agent="SE363-Test/0.2",
        max_attempts=2,
        retry_backoff_seconds=0.25,
        sleeper=sleeps.append,
        transport=httpx.MockTransport(handler),
    )

    assert client.fetch_page(10, 0) == {"value": []}
    assert len(attempts) == 2
    assert sleeps == [0.25]
