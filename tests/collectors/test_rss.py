from datetime import UTC, datetime
from pathlib import Path

from se363_collectors.rss import parse_published_at, parse_rss

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_rss_preserves_source_metadata_and_normalizes_timestamp() -> None:
    articles = parse_rss(
        (FIXTURES / "sample.rss").read_bytes(),
        source="vnexpress",
        category="kinh-doanh",
    )

    assert len(articles) == 2
    assert articles[0].source_item_id == "source-002"
    assert articles[0].source == "vnexpress"
    assert articles[0].category == "kinh-doanh"
    assert articles[0].published_at == datetime(2026, 12, 5, 3, 30, tzinfo=UTC)
    assert articles[0].published_at_raw == "Sat, 05 Dec 2026 10:30:00 +0700"
    assert articles[0].summary == "Tóm tắt bài thứ hai."


def test_parse_rss_keeps_missing_or_invalid_timestamp_nullable() -> None:
    payload = b"""<rss version='2.0'><channel><item><guid>x</guid><title>T</title>
    <link>https://example.invalid/x</link><pubDate>not-a-date</pubDate></item></channel></rss>"""

    article = parse_rss(payload, source="cafef", category="doanh-nghiep")[0]

    assert article.published_at is None
    assert article.published_at_raw == "not-a-date"


def test_naive_vietnamese_rss_timestamp_uses_publisher_timezone() -> None:
    assert parse_published_at("12/10/2026 12:53:00 AM") == datetime(
        2026, 12, 9, 17, 53, tzinfo=UTC
    )
