from datetime import UTC, datetime

import pytest
from jsonschema import ValidationError

from se363_collectors.bronze import build_bronze_observation, validate_bronze
from se363_collectors.models import DiscoveredArticle, ExtractedArticle


def _discovered() -> DiscoveredArticle:
    return DiscoveredArticle(
        source="vnexpress",
        category="kinh-doanh",
        source_item_id="source-002",
        url="https://example.invalid/business/source-002?utm_source=rss",
        title="Feed title",
        summary="Feed summary",
        published_at_raw="Sat, 05 Dec 2026 10:30:00 +0700",
        published_at=datetime(2026, 12, 5, 3, 30, tzinfo=UTC),
    )


def test_bronze_observation_reuses_p0_identity_hash_and_contract() -> None:
    prepared = build_bronze_observation(
        discovered=_discovered(),
        extracted=ExtractedArticle(
            title="Ngân hàng A công bố kết quả mới",
            content="Nội dung thử nghiệm.",
            author=None,
        ),
        ingestion_id="4d61d43a-f671-4f4a-95de-b5a57a4df1ed",
        collected_at=datetime(2026, 12, 6, 1, 2, 3, tzinfo=UTC),
    )

    assert (
        prepared.article_id
        == "b6ba0909f253baa69bb6fcf40d95c6615c0c797b5347c111ec6629a3753eb625"
    )
    assert (
        prepared.content_hash
        == "e6df60623e0dcd166c0412ebb28dc556c02f9f774b7bde85dbc7a6384abfbc46"
    )
    assert prepared.record == {
        "ingestion_id": "4d61d43a-f671-4f4a-95de-b5a57a4df1ed",
        "source": "vnexpress",
        "source_item_id": "source-002",
        "original_url": "https://example.invalid/business/source-002?utm_source=rss",
        "raw_title": "Ngân hàng A công bố kết quả mới",
        "raw_content": "Nội dung thử nghiệm.",
        "raw_html": None,
        "raw_object_uri": None,
        "published_at_raw": "Sat, 05 Dec 2026 10:30:00 +0700",
        "collected_at": "2026-12-06T01:02:03Z",
        "content_hash": "e6df60623e0dcd166c0412ebb28dc556c02f9f774b7bde85dbc7a6384abfbc46",
        "collector_version": "0.1.0",
        "schema_version": "1.0.0",
        "ingestion_timestamp": "2026-12-06T01:02:03Z",
    }
    validate_bronze(prepared.record)


def test_bronze_observation_rejects_naive_collected_timestamp() -> None:
    with pytest.raises(ValueError, match="collected_at must be timezone-aware"):
        build_bronze_observation(
            discovered=_discovered(),
            extracted=ExtractedArticle(title="Title", content="Content", author=None),
            ingestion_id="observation-1",
            collected_at=datetime(2026, 12, 6, 1, 2, 3),
        )


def test_bronze_validator_rejects_fields_outside_p0_contract() -> None:
    prepared = build_bronze_observation(
        discovered=_discovered(),
        extracted=ExtractedArticle(title="Title", content="Content", author=None),
        ingestion_id="observation-1",
        collected_at=datetime(2026, 12, 6, 1, 2, 3, tzinfo=UTC),
    )
    prepared.record["article_id"] = prepared.article_id

    with pytest.raises(ValidationError):
        validate_bronze(prepared.record)
