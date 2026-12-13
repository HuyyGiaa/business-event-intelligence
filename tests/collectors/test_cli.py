import json
from pathlib import Path

import pytest

from se363_collectors import cli
from se363_collectors.cli import main
from se363_collectors.kafka import PublishReceipt
from se363_contracts.semantics import article_id_for

FIXTURES = Path(__file__).parent / "fixtures"


def test_discover_cli_outputs_metadata_only_and_updates_discovery_cursor(
    tmp_path: Path, capsys: object
) -> None:
    state_path = tmp_path / "state.json"

    exit_code = main(
        [
            "discover",
            "--source",
            "vnexpress",
            "--category",
            "kinh-doanh",
            "--start-date",
            "2026-12-04",
            "--end-date",
            "2026-12-05",
            "--max-articles",
            "10",
            "--state",
            str(state_path),
            "--rss-file",
            str(FIXTURES / "sample.rss"),
        ]
    )

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    rows = [json.loads(line) for line in captured.out.splitlines()]
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert len(rows) == 2
    assert {row["rights_scope"] for row in rows} == {"METADATA_DISCOVERY_ONLY"}
    assert state["feeds"]["vnexpress:kinh-doanh"]["observations"] == {}
    assert "discovered=2" in captured.err


def test_collect_fixtures_cli_writes_bronze_records(
    tmp_path: Path, capsys: object
) -> None:
    article_dir = tmp_path / "articles"
    article_dir.mkdir()
    html = (FIXTURES / "vnexpress_article.html").read_text(encoding="utf-8")
    for url in (
        "https://example.invalid/business/source-001",
        "https://example.invalid/business/source-002?utm_source=rss",
    ):
        article_id = article_id_for("vnexpress", url)
        (article_dir / f"{article_id}.html").write_text(html, encoding="utf-8")
    output_path = tmp_path / "bronze.jsonl"

    exit_code = main(
        [
            "collect-fixtures",
            "--source",
            "vnexpress",
            "--category",
            "kinh-doanh",
            "--start-date",
            "2026-12-04",
            "--end-date",
            "2026-12-05",
            "--max-articles",
            "10",
            "--state",
            str(tmp_path / "state.json"),
            "--rss-file",
            str(FIXTURES / "sample.rss"),
            "--article-dir",
            str(article_dir),
            "--output",
            str(output_path),
        ]
    )

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    rows = [
        json.loads(line)
        for line in output_path.read_text(encoding="utf-8").splitlines()
    ]
    assert exit_code == 0
    assert len(rows) == 2
    assert {row["schema_version"] for row in rows} == {"1.0.0"}
    assert "emitted=2" in captured.err


def test_poll_live_cli_runs_metadata_only_without_publication(
    tmp_path: Path, capsys: object
) -> None:
    state_path = tmp_path / "state.json"

    exit_code = main(
        [
            "poll-live",
            "--source",
            "vnexpress",
            "--category",
            "kinh-doanh",
            "--max-articles",
            "10",
            "--poll-interval",
            "0.001",
            "--max-cycles",
            "1",
            "--state",
            str(state_path),
            "--rss-file",
            str(FIXTURES / "sample.rss"),
        ]
    )

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert "rights_scope" in captured.out
    assert "published=0" in captured.err
    assert state["feeds"]["vnexpress:kinh-doanh"]["observations"] == {}
    assert state["feeds"]["vnexpress:kinh-doanh"]["publications"] == {}


def test_publish_fixtures_cli_uses_acknowledged_kafka_path(
    tmp_path: Path, capsys: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    article_dir = tmp_path / "articles"
    article_dir.mkdir()
    html = (FIXTURES / "vnexpress_article.html").read_text(encoding="utf-8")
    for url in (
        "https://example.invalid/business/source-001",
        "https://example.invalid/business/source-002?utm_source=rss",
    ):
        (article_dir / f"{article_id_for('vnexpress', url)}.html").write_text(
            html, encoding="utf-8"
        )

    class Transport:
        def __init__(self, **_: object) -> None:
            self.calls: list[bytes] = []

        def send(
            self, *, topic: str, key: bytes, value: bytes, timeout_seconds: float
        ) -> PublishReceipt:
            self.calls.append(value)
            return PublishReceipt(topic=topic, partition=0, offset=len(self.calls) - 1)

        def close(self, timeout_seconds: float) -> None:
            return None

    transport = Transport()
    monkeypatch.setattr(cli, "ConfluentKafkaTransport", lambda **_: transport)

    exit_code = main(
        [
            "publish-fixtures",
            "--source",
            "vnexpress",
            "--category",
            "kinh-doanh",
            "--max-articles",
            "10",
            "--state",
            str(tmp_path / "state.json"),
            "--rss-file",
            str(FIXTURES / "sample.rss"),
            "--article-dir",
            str(article_dir),
            "--brokers",
            "redpanda.invalid:9092",
        ]
    )

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert exit_code == 0
    assert len(transport.calls) == 2
    assert "published=2" in captured.err


def test_collect_remote_rejects_unapproved_target_before_article_http(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="currently available only"):
        main(
            [
                "collect-remote",
                "--source",
                "vnexpress",
                "--category",
                "kinh-doanh",
                "--start-date",
                "2026-12-01",
                "--end-date",
                "2026-12-10",
                "--max-articles",
                "10",
                "--state",
                str(tmp_path / "state.json"),
                "--output",
                str(tmp_path / "bronze.jsonl"),
            ]
        )

    assert not (tmp_path / "bronze.jsonl").exists()


def test_quality_report_cli_writes_local_report(tmp_path: Path) -> None:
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
    report_path = tmp_path / "quality.json"

    assert (
        main(
            [
                "quality-report",
                "--input",
                str(bronze),
                "--output",
                str(report_path),
            ]
        )
        == 0
    )

    assert json.loads(report_path.read_text(encoding="utf-8"))["article_count"] == 1


def test_historical_discover_indexed_fetches_declared_categories_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    """Catch an indexed task drifting outside its fixed source/category mapping."""

    tasks = [
        {
            "source": "baodautu",
            "run_id": "baodautu-pilot-001",
            "date_from": "2026-12-01",
            "date_to": "2026-12-12",
            "historical_cutoff": "2026-12-13T00:00:00+07:00",
            "collector_version": "0.3.0",
            "max_articles": 50,
            "categories": ["kinh-doanh", "dau-tu-tai-chinh"],
        }
    ]
    tasks_path = tmp_path / "tasks.json"
    tasks_path.write_text(json.dumps(tasks), encoding="utf-8")

    class Store:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}

        def get_bytes(self, key: str) -> bytes:
            return self.objects[key]

        def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None:
            self.objects[key] = value

        def exists(self, key: str) -> bool:
            return key in self.objects

        def list_prefix(self, prefix: str) -> tuple[str, ...]:
            return tuple(key for key in self.objects if key.startswith(prefix))

    store = Store()
    requested: list[str] = []

    class Fetcher:
        def __init__(self, **_: object) -> None:
            pass

        def fetch_rss(self, url: str) -> bytes:
            requested.append(url)
            return (FIXTURES / "sample.rss").read_bytes()

    monkeypatch.setattr(cli, "S3ObjectStore", lambda **_: store)
    monkeypatch.setattr(cli, "HttpFetcher", Fetcher)

    arguments = [
        "historical-discover-indexed",
        "--tasks-file",
        str(tasks_path),
        "--task-index",
        "0",
        "--endpoint",
        "http://seaweedfs.invalid:8333",
        "--minimum-interval",
        "0",
    ]
    assert main(arguments) == 0
    assert main(arguments) == 0

    manifests = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()  # type: ignore[attr-defined]
    ]
    manifest = manifests[0]
    assert manifest["source"] == "baodautu"
    assert manifests[1] == manifest
    assert requested == [
        "https://baodautu.vn/kinh-doanh.rss",
        "https://baodautu.vn/dau-tu-tai-chinh.rss",
    ]
