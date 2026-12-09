from datetime import date, datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession
from se363_data_platform.streaming.silver_contract import silver_schema
from se363_data_platform.streaming.silver_publish import (
    mark_news_clean_published,
    pending_news_clean_publications,
    prepare_news_clean_messages,
)

ARTICLE_ID = "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851"


def _silver_record(version: int, status: str) -> dict[str, object]:
    return {
        "article_id": ARTICLE_ID,
        "article_version": version,
        "source": "synthetic",
        "canonical_url": "https://example.invalid/business/source-001",
        "title": "Doanh nghiệp A ký hợp đồng thử nghiệm",
        "clean_content": f"Nội dung phiên bản {version}.",
        "published_at": datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
        "collected_at": datetime(2026, 12, 5, 3 + version, 0, tzinfo=timezone.utc),
        "language": "vi" if status != "INVALID" else "und",
        "author": None,
        "content_hash": str(version) * 64,
        "word_count": 4,
        "published_date": date(2026, 12, 5),
        "processing_status": status,
    }


def test_publication_ledger_suppresses_acked_and_ineligible_revisions(
    spark: SparkSession, tmp_path: Path
) -> None:
    silver_path = str(tmp_path / "silver")
    state_path = str(tmp_path / "publications")
    silver = spark.createDataFrame(
        [_silver_record(1, "VALID"), _silver_record(2, "INVALID")], silver_schema()
    )
    silver.write.format("delta").save(silver_path)
    affected = spark.createDataFrame(
        [(ARTICLE_ID, 1), (ARTICLE_ID, 2)], ["article_id", "article_version"]
    )

    pending = pending_news_clean_publications(affected, silver_path, state_path)
    assert [(row.article_id, row.article_version) for row in pending.collect()] == [(ARTICLE_ID, 1)]

    mark_news_clean_published(pending, state_path)
    assert pending_news_clean_publications(affected, silver_path, state_path).isEmpty()


def test_prepared_message_is_valid_news_clean_wire_payload(
    spark: SparkSession,
) -> None:
    pending = spark.createDataFrame([_silver_record(1, "VALID")], silver_schema())

    message = prepare_news_clean_messages(pending).first()

    assert message.key == ARTICLE_ID
    assert '"article_version":1' in message.value
    assert '"published_at":"2026-12-05T01:00:00Z"' in message.value
    assert '"author":null' in message.value
