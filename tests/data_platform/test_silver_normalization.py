import copy
import json
from datetime import date, datetime, timezone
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
        "published_at": datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
        "collected_at": datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc),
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
    assert normalized["collected_at"] == datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc)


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


@pytest.mark.parametrize(
    ("title", "content", "expected"),
    [
        (
            "FPT cong bo ket qua kinh doanh",
            "Cong ty FPT cong bo loi nhuan tang 20 phan tram trong quy nay.",
            "vi",
        ),
        (
            "Nguyễn Văn An joins the board",
            "Nguyễn Văn An said the company will launch a new product next week.",
            "und",
        ),
        (
            "FPT ra mat AI Cloud",
            "Cong ty FPT ra mat san pham AI Cloud moi va doanh thu tang manh trong quy nay.",
            "vi",
        ),
        ("Tang truong", "Loi nhuan tang.", "und"),
        ("FPT 2026", "FPT 2026 20 3000 50%.", "und"),
    ],
)
def test_language_detection_uses_conservative_lexical_evidence(
    title: str, content: str, expected: str
) -> None:
    observation = _observation()
    observation["raw_title"] = title
    observation["raw_content"] = content

    normalized = normalize_bronze_observation(observation)

    assert normalized["language"] == expected


def test_language_detection_does_not_change_identity_or_content_hash_on_replay() -> None:
    first = _observation()
    first["raw_title"] = "FPT cong bo ket qua kinh doanh"
    first["raw_content"] = "Cong ty FPT cong bo loi nhuan tang 20 phan tram trong quy nay."
    replay = copy.deepcopy(first)
    replay["ingestion_id"] = "obs-unaccented-replay"
    replay["collected_at"] = "2026-12-05T04:00:00Z"
    replay["ingestion_timestamp"] = "2026-12-05T04:00:01Z"

    normalized_first = normalize_bronze_observation(first)
    normalized_replay = normalize_bronze_observation(replay)

    assert normalized_first["language"] == normalized_replay["language"] == "vi"
    assert normalized_first["article_id"] == normalized_replay["article_id"]
    assert normalized_first["content_hash"] == normalized_replay["content_hash"]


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
