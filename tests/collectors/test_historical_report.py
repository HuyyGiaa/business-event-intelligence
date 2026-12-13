"""Consolidated historical campaign report behavior."""

from __future__ import annotations

from se363_collectors.historical.report import build_campaign_report


def test_report_counts_source_year_language_revisions_and_lakehouse_accounting() -> None:
    """Catch a report that conflates observations, logical articles and revisions."""

    bronze = [
        {
            "ingestion_id": "i1",
            "source": "worldbank",
            "original_url": "https://example.test/one",
            "published_at_raw": "2024-05-01T00:00:00Z",
            "raw_title": "Một",
            "raw_content": "a" * 10,
        },
        {
            "ingestion_id": "i2",
            "source": "worldbank",
            "original_url": "https://example.test/two",
            "published_at_raw": "2025-06-01T00:00:00Z",
            "raw_title": "Hai",
            "raw_content": "b" * 20,
        },
        {
            "ingestion_id": "i3",
            "source": "voa",
            "original_url": "https://example.test/three",
            "published_at_raw": "2025-07-01T00:00:00Z",
            "raw_title": "Ba",
            "raw_content": "c" * 30,
        },
    ]
    silver = [
        {"article_id": "a1", "article_version": 1, "language": "vi"},
        {"article_id": "a1", "article_version": 2, "language": "vi"},
        {"article_id": "a2", "article_version": 1, "language": "und"},
    ]
    manifest = {
        "input_records": 4,
        "valid_records": 3,
        "rejected_records": 0,
        "duplicate_records": 1,
    }

    report = build_campaign_report(
        bronze,
        silver,
        manifest,
        delta_versions={"bronze": 2, "silver": 1},
    )

    assert report["collection"] == {
        "blocked_or_rejected_items": 0,
        "discovered_urls": 3,
        "duplicate_observations": 1,
        "fetched_pages": None,
        "http_or_extraction_errors": None,
        "metadata_only_discoveries": 0,
        "successfully_extracted_articles": 3,
        "measurement_note": "bounded campaign reused an existing approved full-text artifact",
    }
    assert report["historical_coverage"] == {
        "article_count_by_source": {"voa": 1, "worldbank": 2},
        "article_count_by_year": {"2024": 1, "2025": 2},
        "article_count_by_language": {"und": 1, "vi": 2},
        "content_length": {"max": 30, "mean": 20, "median": 20, "min": 10},
        "earliest_publication": "2024-05-01T00:00:00+00:00",
        "latest_publication": "2025-07-01T00:00:00+00:00",
        "source_count": 2,
    }
    assert report["lakehouse"] == {
        "bronze_observations": 3,
        "delta_versions": {"bronze": 2, "silver": 1},
        "duplicate_records": 1,
        "input_records": 4,
        "merged_records": 3,
        "rejected_records": 0,
        "silver_logical_articles": 2,
        "silver_revisions": 3,
    }


def test_report_preserves_missing_timestamp_and_content_counts() -> None:
    """Catch incomplete data being silently excluded from quality evidence."""

    report = build_campaign_report(
        [
            {
                "ingestion_id": "i1",
                "source": "worldbank",
                "published_at_raw": None,
                "raw_title": "",
                "raw_content": None,
            }
        ],
        [],
        {
            "input_records": 1,
            "valid_records": 1,
            "rejected_records": 0,
            "duplicate_records": 0,
        },
        delta_versions={"bronze": 0, "silver": -1},
    )

    assert report["collection_quality"] == {
        "missing_content": 1,
        "missing_or_ambiguous_publication_timestamp": 1,
        "missing_title": 1,
    }


def test_report_scopes_cumulative_tables_to_selected_batch_ingestion_ids() -> None:
    report = build_campaign_report(
        [
            {
                "ingestion_id": "old",
                "source": "worldbank",
                "original_url": "https://example.test/old",
                "published_at_raw": "2023-01-01T00:00:00Z",
                "raw_title": "Old",
                "raw_content": "old",
                "content_hash": "old-hash",
            },
            {
                "ingestion_id": "new",
                "source": "worldbank",
                "original_url": "https://example.test/new",
                "published_at_raw": "2026-01-01T00:00:00Z",
                "raw_title": "New",
                "raw_content": "new",
                "content_hash": "new-hash",
            },
        ],
        [
            {
                "article_id": "shared-article",
                "article_version": 1,
                "content_hash": "old-hash",
                "language": "vi",
            },
            {
                "article_id": "shared-article",
                "article_version": 2,
                "content_hash": "new-hash",
                "language": "vi",
            },
        ],
        {
            "input_records": 1,
            "valid_records": 1,
            "rejected_records": 0,
            "duplicate_records": 0,
        },
        delta_versions={"bronze": 3, "silver": 2},
        batch_ingestion_ids={"new"},
        batch_article_revisions={("shared-article", "new-hash")},
    )

    assert report["collection"]["successfully_extracted_articles"] == 1
    assert report["historical_coverage"]["article_count_by_year"] == {"2026": 1}
    assert report["lakehouse"]["bronze_observations"] == 1
    assert report["lakehouse"]["silver_logical_articles"] == 1
    assert report["lakehouse"]["silver_revisions"] == 1
