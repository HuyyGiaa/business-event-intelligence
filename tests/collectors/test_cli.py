import json
from pathlib import Path

from se363_collectors.cli import main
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
