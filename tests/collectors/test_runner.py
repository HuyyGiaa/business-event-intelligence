import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from se363_collectors.http import FetchedArticle
from se363_collectors.models import DiscoveredArticle
from se363_collectors.output import JsonlSink, OutputConflict
from se363_collectors.runner import CollectionBounds, HistoricalCollector
from se363_collectors.state import JsonStateStore

FIXTURES = Path(__file__).parent / "fixtures"


def _collector(tmp_path: Path) -> tuple[HistoricalCollector, JsonStateStore, Path]:
    state = JsonStateStore(tmp_path / "state.json")
    output = tmp_path / "bronze.jsonl"
    return HistoricalCollector(state=state, sink=JsonlSink(output)), state, output


def _article_html(_: object) -> str:
    return (FIXTURES / "vnexpress_article.html").read_text(encoding="utf-8")


def test_bounded_collection_orders_oldest_first_and_honors_maximum(
    tmp_path: Path,
) -> None:
    collector, _, output = _collector(tmp_path)

    result = collector.collect_fixtures(
        source="vnexpress",
        category="kinh-doanh",
        rss_payload=(FIXTURES / "sample.rss").read_bytes(),
        article_loader=_article_html,
        bounds=CollectionBounds(
            start_date=date(2026, 12, 4),
            end_date=date(2026, 12, 5),
            max_articles=1,
        ),
    )

    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert result.emitted == 1
    assert rows[0]["source_item_id"] == "source-001"


def test_replay_does_not_duplicate_committed_observation(tmp_path: Path) -> None:
    collector, _, output = _collector(tmp_path)
    arguments = {
        "source": "vnexpress",
        "category": "kinh-doanh",
        "rss_payload": (FIXTURES / "sample.rss").read_bytes(),
        "article_loader": _article_html,
        "bounds": CollectionBounds(date(2026, 12, 4), date(2026, 12, 5), 10),
    }

    first = collector.collect_fixtures(**arguments)
    replay = collector.collect_fixtures(**arguments)

    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert first.emitted == 2
    assert replay.emitted == 0
    assert replay.skipped_committed == 2
    assert len(rows) == 2
    assert len({row["ingestion_id"] for row in rows}) == 2


def test_retry_after_sink_write_reuses_the_exact_pending_observation(
    tmp_path: Path,
) -> None:
    state = JsonStateStore(tmp_path / "state.json")
    output = tmp_path / "bronze.jsonl"

    class CrashAfterWriteSink:
        def write(self, record: dict[str, object]) -> bool:
            JsonlSink(output).write(record)
            raise RuntimeError("simulated crash before state commit")

    first = HistoricalCollector(
        state=state,
        sink=CrashAfterWriteSink(),  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 12, 6, 1, 0, tzinfo=UTC),
    )
    arguments = {
        "source": "vnexpress",
        "category": "kinh-doanh",
        "rss_payload": (FIXTURES / "sample.rss").read_bytes(),
        "article_loader": _article_html,
        "bounds": CollectionBounds(date(2026, 12, 4), date(2026, 12, 4), 1),
    }

    with pytest.raises(RuntimeError, match="simulated crash"):
        first.collect_fixtures(**arguments)

    retry = HistoricalCollector(
        state=JsonStateStore(tmp_path / "state.json"),
        sink=JsonlSink(output),
        clock=lambda: datetime(2026, 12, 6, 2, 0, tzinfo=UTC),
    )
    result = retry.collect_fixtures(**arguments)

    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert result.emitted == 1
    assert len(rows) == 1
    assert rows[0]["collected_at"] == "2026-12-06T01:00:00Z"


def test_changed_content_emits_revision_observation_with_same_article_identity(
    tmp_path: Path,
) -> None:
    collector, _, output = _collector(tmp_path)
    rss_payload = (FIXTURES / "sample.rss").read_bytes()
    bounds = CollectionBounds(date(2026, 12, 5), date(2026, 12, 5), 10)

    collector.collect_fixtures(
        "vnexpress", "kinh-doanh", rss_payload, _article_html, bounds
    )

    def revised_html(_: object) -> str:
        return (
            (FIXTURES / "vnexpress_article.html")
            .read_text(encoding="utf-8")
            .replace("Nội dung thứ hai.", "Nội dung revision.")
        )

    collector.collect_fixtures(
        "vnexpress", "kinh-doanh", rss_payload, revised_html, bounds
    )

    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 2
    assert rows[0]["original_url"] == rows[1]["original_url"]
    assert rows[0]["content_hash"] != rows[1]["content_hash"]
    assert rows[0]["ingestion_id"] != rows[1]["ingestion_id"]


def test_metadata_discovery_is_incremental_but_does_not_create_observations(
    tmp_path: Path,
) -> None:
    collector, state, _ = _collector(tmp_path)
    bounds = CollectionBounds(date(2026, 12, 4), date(2026, 12, 5), 10)

    first = collector.discover(
        "vnexpress", "kinh-doanh", (FIXTURES / "sample.rss").read_bytes(), bounds
    )
    replay = collector.discover(
        "vnexpress", "kinh-doanh", (FIXTURES / "sample.rss").read_bytes(), bounds
    )

    assert len(first) == 2
    assert replay == []
    assert (
        state.observation_status(
            "vnexpress", "kinh-doanh", first[0]["article_id"], "any-content-hash"
        )
        is None
    )


def test_metadata_discovery_emits_changed_item_without_marking_it_published(
    tmp_path: Path,
) -> None:
    collector, state, _ = _collector(tmp_path)
    bounds = CollectionBounds(date(2026, 12, 4), date(2026, 12, 5), 10)
    original = (FIXTURES / "sample.rss").read_bytes()
    changed = original.replace(
        "Tóm tắt bài thứ hai.".encode(), "Tóm tắt đã cập nhật.".encode()
    )

    first = collector.discover("vnexpress", "kinh-doanh", original, bounds)
    second = collector.discover("vnexpress", "kinh-doanh", changed, bounds)

    assert len(first) == 2
    assert len(second) == 1
    assert second[0]["article_id"] == first[1]["article_id"]
    assert second[0]["processing_disposition"] == "METADATA_CHANGED"
    assert second[0]["rights_scope"] == "METADATA_DISCOVERY_ONLY"
    assert (
        state.publication_status(
            "vnexpress",
            "kinh-doanh",
            second[0]["article_id"],
            "any-content-hash",
            "news.raw",
        )
        is None
    )


def test_jsonl_sink_rejects_same_ingestion_id_with_different_payload(
    tmp_path: Path,
) -> None:
    sink = JsonlSink(tmp_path / "bronze.jsonl")
    sink.write({"ingestion_id": "observation-1", "source": "cafef"})

    with pytest.raises(OutputConflict, match="observation-1"):
        sink.write({"ingestion_id": "observation-1", "source": "vnexpress"})


def test_collection_bounds_reject_invalid_range_and_limit() -> None:
    with pytest.raises(ValueError, match="start_date"):
        CollectionBounds(date(2026, 12, 6), date(2026, 12, 5), 10)
    with pytest.raises(ValueError, match="max_articles"):
        CollectionBounds(date(2026, 12, 5), date(2026, 12, 5), 0)


def _worldbank_article(identifier: str) -> DiscoveredArticle:
    return DiscoveredArticle(
        source="worldbank",
        category="vietnamese-press-releases",
        source_item_id=identifier,
        url=f"https://www.worldbank.org/vi/news/press-release/2026/12/09/{identifier}",
        title="Tin kinh tế Việt Nam",
        summary="Thông tin kinh tế.",
        published_at_raw="2026-12-09T03:31:17Z",
        published_at=datetime(2026, 12, 9, 3, 31, 17, tzinfo=UTC),
    )


def _worldbank_html(title: str, content: str) -> str:
    return f"""
    <html><main><div></div><div>
      <div class="news-metadata"><div><div>jcrtitle</div><div>{title}</div></div></div>
      <div class="custom-text"><div></div><div>{content}</div></div>
    </div></main></html>
    """


def test_remote_collection_emits_valid_articles_and_reports_extraction_failures(
    tmp_path: Path,
) -> None:
    collector, _, output = _collector(tmp_path)
    first = _worldbank_article("valid")
    second = _worldbank_article("invalid")
    valid_content = (
        "Kinh tế Việt Nam tiếp tục tăng trưởng nhờ đầu tư, xuất khẩu và năng suất của "
        "doanh nghiệp trong nước. Báo cáo đề xuất phát triển thị trường vốn, củng cố "
        "hệ thống ngân hàng và tạo thêm nhiều việc làm có chất lượng trong dài hạn."
    )

    class Fetcher:
        def fetch_many(self, articles, adapter):
            del adapter
            return [
                FetchedArticle(
                    article=articles[0],
                    html=_worldbank_html("Báo cáo kinh tế Việt Nam", valid_content),
                ),
                FetchedArticle(
                    article=articles[1],
                    html=_worldbank_html("Tin lỗi", "Quá ngắn."),
                ),
            ]

    result = collector.collect_remote(
        "worldbank",
        "vietnamese-press-releases",
        [first, second],
        Fetcher(),
    )

    rows = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert result.emitted == 1
    assert result.failed_extraction == 1
    assert result.skipped_committed == 0
    assert rows[0]["source"] == "worldbank"
    assert rows[0]["source_item_id"] == "valid"
    assert rows[0]["raw_content"] == valid_content


def test_remote_collection_replay_is_idempotent(tmp_path: Path) -> None:
    collector, _, output = _collector(tmp_path)
    article = _worldbank_article("replay")
    content = (
        "Ngân hàng Thế giới công bố một báo cáo dài về đầu tư, thương mại và năng suất "
        "doanh nghiệp tại Việt Nam. Nội dung này đủ dài để vượt qua kiểm tra chất lượng "
        "và tạo một quan sát Bronze hợp lệ cho bài kiểm thử phát lại."
    )

    class Fetcher:
        def fetch_many(self, articles, adapter):
            del adapter
            return [
                FetchedArticle(
                    article=articles[0],
                    html=_worldbank_html("Báo cáo đầu tư Việt Nam", content),
                )
            ]

    first = collector.collect_remote(
        "worldbank", "vietnamese-press-releases", [article], Fetcher()
    )
    replay = collector.collect_remote(
        "worldbank", "vietnamese-press-releases", [article], Fetcher()
    )

    assert first.emitted == 1
    assert replay.emitted == 0
    assert replay.skipped_committed == 1
    assert len(output.read_text(encoding="utf-8").splitlines()) == 1
