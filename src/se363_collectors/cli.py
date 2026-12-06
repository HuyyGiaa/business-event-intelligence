"""Command-line entry point for bounded P1.2A discovery and fixture collection."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from se363_contracts.semantics import article_id_for

from .http import HttpFetcher
from .models import DiscoveredArticle
from .output import JsonlSink
from .runner import CollectionBounds, HistoricalCollector
from .sources import get_source_adapter, source_names
from .state import JsonStateStore


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    options = parser.parse_args(arguments)
    bounds = CollectionBounds(
        start_date=options.start_date,
        end_date=options.end_date,
        max_articles=options.max_articles,
    )
    adapter = get_source_adapter(options.source)
    adapter.rss_url(options.category)
    state = JsonStateStore(options.state)

    if options.command == "discover":
        if options.rss_file is None:
            rss_payload = HttpFetcher(user_agent=options.user_agent).fetch_rss(
                adapter.rss_url(options.category)
            )
        else:
            rss_payload = options.rss_file.read_bytes()
        collector = HistoricalCollector(state=state)
        discoveries = collector.discover(
            options.source, options.category, rss_payload, bounds
        )
        for discovery in discoveries:
            print(json.dumps(discovery, ensure_ascii=False, sort_keys=True))
        print(f"discovered={len(discoveries)}", file=sys.stderr)
        return 0

    collector = HistoricalCollector(state=state, sink=JsonlSink(options.output))
    rss_payload = options.rss_file.read_bytes()

    def load_article(article: DiscoveredArticle) -> str:
        article_url = article.url
        article_id = article_id_for(options.source, article_url)
        fixture_path = options.article_dir / f"{article_id}.html"
        if not fixture_path.is_file():
            raise FileNotFoundError(f"article fixture not found: {fixture_path}")
        return fixture_path.read_text(encoding="utf-8")

    result = collector.collect_fixtures(
        options.source,
        options.category,
        rss_payload,
        load_article,
        bounds,
    )
    print(
        f"emitted={result.emitted} skipped_committed={result.skipped_committed} "
        f"skipped_missing_timestamp={result.skipped_missing_timestamp}",
        file=sys.stderr,
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="se363-collectors")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser(
        "discover",
        help="discover RSS metadata only; never fetch article full text",
    )
    _add_common_arguments(discover)
    discover.add_argument("--rss-file", type=Path)
    discover.add_argument("--user-agent", default="SE363-Collector/0.1")

    fixtures = subparsers.add_parser(
        "collect-fixtures",
        help="extract local synthetic HTML fixtures into Bronze-compatible JSONL",
    )
    _add_common_arguments(fixtures)
    fixtures.add_argument("--rss-file", type=Path, required=True)
    fixtures.add_argument("--article-dir", type=Path, required=True)
    fixtures.add_argument("--output", type=Path, required=True)
    return parser


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", required=True, choices=source_names())
    parser.add_argument("--category", required=True)
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument("--max-articles", required=True, type=int)
    parser.add_argument("--state", required=True, type=Path)


if __name__ == "__main__":
    raise SystemExit(main())
