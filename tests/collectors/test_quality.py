import json
from pathlib import Path

from se363_collectors.quality import build_quality_report


def test_quality_report_covers_counts_missing_duplicates_lengths_and_languages(
    tmp_path: Path,
) -> None:
    bronze = tmp_path / "bronze.jsonl"
    rows = [
        {
            "ingestion_id": "i1",
            "source": "worldbank",
            "original_url": "https://example.test/a",
            "content_hash": "h1",
            "raw_title": "Tin một",
            "raw_content": "Một hai ba bốn",
            "published_at_raw": "2026-12-09T00:00:00Z",
        },
        {
            "ingestion_id": "i2",
            "source": "worldbank",
            "original_url": "https://example.test/a",
            "content_hash": "h1",
            "raw_title": "Tin một",
            "raw_content": "Một hai ba bốn",
            "published_at_raw": "2026-12-09T00:00:00Z",
        },
        {
            "ingestion_id": "i3",
            "source": "voa",
            "original_url": "https://example.test/b",
            "content_hash": "h2",
            "raw_title": "",
            "raw_content": "Nội dung dài hơn một chút",
            "published_at_raw": None,
        },
    ]
    bronze.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    silver = tmp_path / "silver.jsonl"
    silver.write_text(
        json.dumps({"language": "vi"}) + "\n" + json.dumps({"language": "und"}) + "\n",
        encoding="utf-8",
    )

    report = build_quality_report(bronze, silver_path=silver)

    assert report["article_count"] == 3
    assert report["source_distribution"] == {"voa": 1, "worldbank": 2}
    assert report["missing_fields"] == {
        "published_at_raw": 1,
        "raw_content": 0,
        "raw_title": 1,
    }
    assert report["duplicate_observation_count"] == 1
    assert report["duplicate_observation_rate"] == 1 / 3
    assert report["content_lengths"] == {
        "max": 25,
        "mean": 53 / 3,
        "median": 14,
        "min": 14,
    }
    assert report["language_distribution"] == {"und": 1, "vi": 1}


def test_quality_report_accepts_silver_readback_summary(tmp_path: Path) -> None:
    bronze = tmp_path / "bronze.jsonl"
    bronze.write_text(
        json.dumps(
            {
                "ingestion_id": "i1",
                "source": "worldbank",
                "original_url": "https://example.test/a",
                "content_hash": "h1",
                "raw_title": "Tin",
                "raw_content": "Nội dung",
                "published_at_raw": "2026-12-09T00:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    silver = tmp_path / "silver-readback.json"
    silver.write_text(
        json.dumps(
            {"record_count": 2, "rows": [{"language": "vi"}, {"language": "vi"}]}
        )
        + "\n",
        encoding="utf-8",
    )

    report = build_quality_report(bronze, silver_path=silver)

    assert report["language_distribution"] == {"vi": 2}
