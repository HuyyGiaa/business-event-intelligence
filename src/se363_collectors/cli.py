"""Command-line entry point for historical and live collector workflows."""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from se363_contracts.semantics import article_id_for

from .http import HttpFetcher
from .kafka import ConfluentKafkaTransport, NewsRawProducer
from .live import LiveNewsIngestion, PollingLoop, RetryingRssFetcher
from .models import DiscoveredArticle
from .output import JsonlSink
from .runner import CollectionBounds, HistoricalCollector
from .sources import get_source_adapter, source_names
from .state import JsonStateStore


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    options = parser.parse_args(arguments)

    if options.command == "poll-live":
        return _poll_live(options)
    if options.command == "publish-fixtures":
        return _publish_fixtures(options)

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

    poll_live = subparsers.add_parser(
        "poll-live",
        help="continuously discover permitted RSS metadata; never publish full text",
    )
    _add_live_arguments(poll_live)
    poll_live.add_argument("--poll-interval", type=float, required=True)
    poll_live.add_argument("--max-cycles", type=int)
    poll_live.add_argument("--rss-file", type=Path)
    poll_live.add_argument("--user-agent", default="SE363-Collector/0.2")
    poll_live.add_argument("--fetch-attempts", type=int, default=3)

    publish = subparsers.add_parser(
        "publish-fixtures",
        help="publish local synthetic full-content fixtures to news.raw",
    )
    _add_live_arguments(publish)
    publish.add_argument("--rss-file", type=Path, required=True)
    publish.add_argument("--article-dir", type=Path, required=True)
    publish.add_argument("--brokers", required=True)
    publish.add_argument("--publish-attempts", type=int, default=3)
    publish.add_argument("--ack-timeout", type=float, default=10.0)
    return parser


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", required=True, choices=source_names())
    parser.add_argument("--category", required=True)
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument("--max-articles", required=True, type=int)
    parser.add_argument("--state", required=True, type=Path)


def _add_live_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", required=True, choices=source_names())
    parser.add_argument("--category", required=True)
    parser.add_argument("--max-articles", required=True, type=int)
    parser.add_argument("--state", required=True, type=Path)


def _poll_live(options: argparse.Namespace) -> int:
    adapter = get_source_adapter(options.source)
    rss_url = adapter.rss_url(options.category)
    state = JsonStateStore(options.state)
    collector = HistoricalCollector(state=state)
    bounds = CollectionBounds(date.min, date.max, options.max_articles)
    fetcher = HttpFetcher(user_agent=options.user_agent)
    retrying_fetcher = RetryingRssFetcher(
        fetch=fetcher.fetch_rss,
        max_attempts=options.fetch_attempts,
    )
    stop_event = threading.Event()

    def poll_once() -> None:
        if options.rss_file is None:
            rss_payload = retrying_fetcher.fetch(rss_url)
        else:
            rss_payload = options.rss_file.read_bytes()
        discoveries = collector.discover(
            options.source, options.category, rss_payload, bounds
        )
        for discovery in discoveries:
            print(json.dumps(discovery, ensure_ascii=False, sort_keys=True))
        print(
            f"discovered={len(discoveries)} published=0 rights_gate=metadata-only",
            file=sys.stderr,
        )

    previous_handlers = _install_signal_handlers(stop_event)
    try:
        PollingLoop(
            poll_once=poll_once,
            close=lambda: None,
            interval_seconds=options.poll_interval,
            stop_event=stop_event,
            max_cycles=options.max_cycles,
            on_error=lambda error: print(
                f"poll_error={type(error).__name__}: {error}", file=sys.stderr
            ),
        ).run()
    finally:
        _restore_signal_handlers(previous_handlers)
    return 0


def _publish_fixtures(options: argparse.Namespace) -> int:
    adapter = get_source_adapter(options.source)
    adapter.rss_url(options.category)
    transport = ConfluentKafkaTransport(brokers=options.brokers)
    producer = NewsRawProducer(
        transport=transport,
        max_attempts=options.publish_attempts,
        acknowledgement_timeout_seconds=options.ack_timeout,
    )
    ingestion = LiveNewsIngestion(
        state=JsonStateStore(options.state), producer=producer
    )

    def load_article(article: DiscoveredArticle) -> str:
        article_id = article_id_for(options.source, article.url)
        fixture_path = options.article_dir / f"{article_id}.html"
        if not fixture_path.is_file():
            raise FileNotFoundError(f"article fixture not found: {fixture_path}")
        return fixture_path.read_text(encoding="utf-8")

    try:
        result = ingestion.poll_once(
            options.source,
            options.category,
            options.rss_file.read_bytes(),
            load_article,
            max_articles=options.max_articles,
        )
    finally:
        ingestion.close()
    print(
        f"examined={result.examined} published={result.published} "
        f"skipped_acknowledged={result.skipped_acknowledged}",
        file=sys.stderr,
    )
    return 0


def _install_signal_handlers(
    stop_event: threading.Event,
) -> dict[signal.Signals, signal.Handlers]:
    previous: dict[signal.Signals, signal.Handlers] = {}

    def request_stop(signum: int, frame: object) -> None:
        stop_event.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous[signum] = signal.getsignal(signum)
        signal.signal(signum, request_stop)
    return previous


def _restore_signal_handlers(
    previous: dict[signal.Signals, signal.Handlers],
) -> None:
    for signum, handler in previous.items():
        signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
