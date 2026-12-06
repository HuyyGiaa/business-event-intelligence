import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from se363_data_platform.streaming.silver_normalization import (
    SilverNormalizationError,
    normalize_bronze_observation,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"


def _observation() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["value"]


def test_normalization_reuses_p0_identity_hash_and_vietnam_timestamp_policy() -> None:
    observation = _observation()
    observation["source"] = " Synthetic "
    observation["original_url"] = (
        "HTTPS://Example.Invalid:443/business/source-001/?utm_source=rss#fragment"
    )

    normalized = normalize_bronze_observation(observation)

    assert normalized == {
        "ingestion_id": "obs-live-002",
        "article_id": "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851",
        "source": "synthetic",
        "canonical_url": "https://example.invalid/business/source-001",
        "title": "Doanh nghiệp A ký hợp đồng thử nghiệm",
        "clean_content": "Dữ liệu tổng hợp đã được cập nhật với một chi tiết mới.",
        "published_at": datetime(2026, 12, 5, 1, 0, tzinfo=UTC),
        "collected_at": datetime(2026, 12, 5, 3, 0, tzinfo=UTC),
        "language": "vi",
        "author": None,
        "content_hash": "4037375bcb71e1db78ef999ba17c854aba6c154866eead56b890b670ad7f5e8b",
        "word_count": 13,
        "published_date": date(2026, 12, 5),
    }


@pytest.mark.parametrize("published_at_raw", [None, "not-a-timestamp", "2026-12-05 08:00:00"])
def test_missing_invalid_or_timezone_free_publication_time_stays_null(
    published_at_raw: str | None,
) -> None:
    observation = _observation()
    observation["published_at_raw"] = published_at_raw

    normalized = normalize_bronze_observation(observation)

    assert normalized["published_at"] is None
    assert normalized["published_date"] is None
    assert normalized["collected_at"] == datetime(2026, 12, 5, 3, 0, tzinfo=UTC)


def test_html_payload_is_cleaned_without_script_or_style_content() -> None:
    observation = _observation()
    observation["raw_content"] = None
    observation["raw_html"] = (
        "<article><h1>Tiêu đề lặp</h1><p>Nội dung&nbsp; tiếng Việt.</p>"
        "<script>tracking()</script><style>.hidden {}</style></article>"
    )

    normalized = normalize_bronze_observation(observation)

    assert normalized["clean_content"] == "Tiêu đề lặp Nội dung tiếng Việt."
    assert normalized["language"] == "vi"


def test_non_vietnamese_content_is_explicitly_ineligible() -> None:
    observation = _observation()
    observation["raw_title"] = "Company signs agreement"
    observation["raw_content"] = "The company signed a new agreement today."

    normalized = normalize_bronze_observation(observation)

    assert normalized["language"] == "und"


def test_missing_inline_content_fails_with_observation_evidence() -> None:
    observation = _observation()
    observation["raw_content"] = None
    observation["raw_html"] = None
    observation["raw_object_uri"] = "s3://rights-approved/article.json"

    with pytest.raises(SilverNormalizationError, match="obs-live-002.*inline content"):
        normalize_bronze_observation(observation)


def test_missing_title_fails_instead_of_inventing_business_content() -> None:
    observation = copy.deepcopy(_observation())
    observation["raw_title"] = None

    with pytest.raises(SilverNormalizationError, match="obs-live-002.*title"):
        normalize_bronze_observation(observation)
