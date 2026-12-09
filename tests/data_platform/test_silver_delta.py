import copy
import json
from datetime import datetime
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from se363_data_platform.streaming.bronze_contract import bronze_schema
from se363_data_platform.streaming.silver_contract import SILVER_FIELD_NAMES
from se363_data_platform.streaming.silver_delta import (
    LateRevisionError,
    commit_silver_batch,
)

FIXTURE = Path(__file__).parents[1] / "fixtures" / "news_raw_message.json"


def _observation(**changes: object) -> dict[str, object]:
    value = json.loads(FIXTURE.read_text(encoding="utf-8"))["value"]
    value.update(changes)
    value["collected_at"] = datetime.fromisoformat(
        str(value["collected_at"]).replace("Z", "+00:00")
    )
    value["ingestion_timestamp"] = datetime.fromisoformat(
        str(value["ingestion_timestamp"]).replace("Z", "+00:00")
    )
    return value


def _batch(spark: SparkSession, *observations: dict[str, object]):
    return spark.createDataFrame(list(observations), bronze_schema())


def test_duplicate_observations_create_one_canonical_version(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _observation()
    duplicate = _observation(
        ingestion_id="obs-live-duplicate",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T04:00:01Z",
    )
    table_path = str(tmp_path / "silver")

    affected = commit_silver_batch(
        _batch(spark, first, duplicate), batch_id=0, table_path=table_path
    )

    rows = spark.read.format("delta").load(table_path).collect()
    assert len(rows) == 1
    assert rows[0].article_version == 1
    assert rows[0].processing_status == "VALID"
    assert rows[0].collected_at == datetime(2026, 12, 5, 3, 0)
    assert [tuple(row) for row in affected.collect()] == [
        (
            "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851",
            1,
        )
    ]


def test_earlier_same_hash_observation_does_not_mutate_persisted_revision(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _observation(collected_at="2026-12-05T05:00:00Z")
    earlier_duplicate = _observation(
        ingestion_id="obs-earlier-duplicate",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T06:00:00Z",
    )
    table_path = str(tmp_path / "silver")

    commit_silver_batch(_batch(spark, first), batch_id=0, table_path=table_path)
    affected = commit_silver_batch(
        _batch(spark, earlier_duplicate), batch_id=1, table_path=table_path
    )

    rows = spark.read.format("delta").load(table_path).collect()
    assert len(rows) == 1
    assert rows[0].article_version == 1
    assert rows[0].collected_at == datetime(2026, 12, 5, 5, 0)
    assert [(row.article_id, row.article_version) for row in affected.collect()] == [
        (
            "e9298a57df72cbc71eb2866801a4e37bfdc0de7507e4d64625175b3243fcb851",
            1,
        )
    ]


def test_revision_is_versioned_and_old_replay_does_not_create_v3(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _observation()
    revision = _observation(
        ingestion_id="obs-live-003",
        raw_content="Nội dung synthetic revision thứ hai.",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T04:00:01Z",
    )
    replay = copy.deepcopy(first)
    table_path = str(tmp_path / "silver")

    commit_silver_batch(_batch(spark, first), batch_id=0, table_path=table_path)
    commit_silver_batch(_batch(spark, revision), batch_id=1, table_path=table_path)
    commit_silver_batch(_batch(spark, replay), batch_id=2, table_path=table_path)

    rows = spark.read.format("delta").load(table_path).orderBy("article_version").collect()
    assert [row.article_version for row in rows] == [1, 2]
    assert [row.processing_status for row in rows] == ["VALID", "VALID_REVISED"]
    assert rows[0].clean_content == "Dữ liệu tổng hợp đã được cập nhật với một chi tiết mới."
    assert rows[1].clean_content == "Nội dung synthetic revision thứ hai."


def test_multiple_revisions_in_one_batch_use_observation_order_not_partition_order(
    spark: SparkSession, tmp_path: Path
) -> None:
    later = _observation(
        ingestion_id="obs-z",
        raw_content="Nội dung phiên bản sau.",
        collected_at="2026-12-05T05:00:00Z",
        ingestion_timestamp="2026-12-05T05:00:01Z",
    )
    earlier = _observation(
        ingestion_id="obs-a",
        raw_content="Nội dung phiên bản trước.",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T04:00:01Z",
    )
    table_path = str(tmp_path / "silver")

    commit_silver_batch(
        _batch(spark, later, earlier).repartition(2), batch_id=0, table_path=table_path
    )

    rows = spark.read.format("delta").load(table_path).orderBy("article_version").collect()
    assert [(row.article_version, row.clean_content) for row in rows] == [
        (1, "Nội dung phiên bản trước."),
        (2, "Nội dung phiên bản sau."),
    ]


def test_unique_late_revision_fails_without_assigning_arbitrary_version(
    spark: SparkSession, tmp_path: Path
) -> None:
    current = _observation(collected_at="2026-12-05T05:00:00Z")
    late = _observation(
        ingestion_id="obs-late",
        raw_content="Nội dung đến trễ chưa thể xếp version.",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T06:00:00Z",
    )
    table_path = str(tmp_path / "silver")
    commit_silver_batch(_batch(spark, current), batch_id=0, table_path=table_path)

    with pytest.raises(LateRevisionError, match="obs-late"):
        commit_silver_batch(_batch(spark, late), batch_id=1, table_path=table_path)

    assert spark.read.format("delta").load(table_path).count() == 1


def test_different_article_is_not_deduplicated_by_similar_content(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _observation()
    other = _observation(
        ingestion_id="obs-other",
        source="other-source",
        original_url="https://other.example.invalid/article-1",
    )
    table_path = str(tmp_path / "silver")

    commit_silver_batch(_batch(spark, first, other), batch_id=0, table_path=table_path)

    rows = spark.read.format("delta").load(table_path).collect()
    assert len(rows) == 2
    assert len({row.article_id for row in rows}) == 2
    assert {row.article_version for row in rows} == {1}


def test_ineligible_article_is_auditable_but_not_marked_valid(
    spark: SparkSession, tmp_path: Path
) -> None:
    english = _observation(
        raw_title="Company signs agreement",
        raw_content="The company signed a new agreement today.",
    )
    table_path = str(tmp_path / "silver")

    commit_silver_batch(_batch(spark, english), batch_id=0, table_path=table_path)

    row = spark.read.format("delta").load(table_path).first()
    assert row.language == "und"
    assert row.processing_status == "INVALID"
    assert tuple(row.asDict()) == SILVER_FIELD_NAMES


def test_unaccented_vietnamese_replay_is_valid_without_extra_version(
    spark: SparkSession, tmp_path: Path
) -> None:
    first = _observation(
        raw_title="FPT cong bo ket qua kinh doanh",
        raw_content="Cong ty FPT cong bo loi nhuan tang 20 phan tram trong quy nay.",
    )
    replay = _observation(
        ingestion_id="obs-unaccented-replay",
        raw_title="FPT cong bo ket qua kinh doanh",
        raw_content="Cong ty FPT cong bo loi nhuan tang 20 phan tram trong quy nay.",
        collected_at="2026-12-05T04:00:00Z",
        ingestion_timestamp="2026-12-05T04:00:01Z",
    )
    table_path = str(tmp_path / "silver")

    commit_silver_batch(_batch(spark, first), batch_id=0, table_path=table_path)
    commit_silver_batch(_batch(spark, replay), batch_id=1, table_path=table_path)

    rows = spark.read.format("delta").load(table_path).collect()
    assert len(rows) == 1
    assert rows[0].article_version == 1
    assert rows[0].language == "vi"
    assert rows[0].processing_status == "VALID"
