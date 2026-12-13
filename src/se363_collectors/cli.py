"""Command-line entry point for historical and live collector workflows."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from se363_contracts.semantics import article_id_for

from .archive import WorldBankArchiveDiscovery, WorldBankSearchClient
from .historical.campaign import (
    CampaignConfig,
    campaign_task_from_index,
    commit_jsonl_shard,
    validate_task_count,
)
from .historical.discovery import (
    MetadataCampaignConfig,
    commit_rss_metadata,
    load_completed_metadata,
)
from .historical.fulltext_campaign import FullTextTaskConfig, run_fulltext_task
from .historical.manifest import ShardManifest
from .historical.merge import merge_completed_shards
from .historical.storage import S3ObjectStore
from .http import ArticleFetcher, HttpFetcher, PoliteSession
from .kafka import ConfluentKafkaTransport, NewsRawProducer
from .live import LiveNewsIngestion, PollingLoop, RetryingRssFetcher
from .models import DiscoveredArticle
from .output import JsonlSink
from .quality import build_quality_report
from .runner import CollectionBounds, HistoricalCollector
from .sources import get_fulltext_profile, get_source_adapter, source_names
from .state import JsonStateStore


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    options = parser.parse_args(arguments)

    if options.command == "historical-run-indexed":
        return _historical_run_indexed(options)
    if options.command == "historical-discover-indexed":
        return _historical_discover_indexed(options)
    if options.command == "historical-crawl-indexed":
        return _historical_crawl_indexed(options)
    if options.command == "historical-merge":
        return _historical_merge(options)
    if options.command == "poll-live":
        return _poll_live(options)
    if options.command == "publish-fixtures":
        return _publish_fixtures(options)
    if options.command == "publish-remote":
        return _publish_remote(options)
    if options.command == "quality-report":
        report = build_quality_report(
            options.input, silver_path=options.silver_readback
        )
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        if options.output is None:
            print(rendered)
        else:
            options.output.parent.mkdir(parents=True, exist_ok=True)
            options.output.write_text(rendered + "\n", encoding="utf-8")
        return 0

    bounds = CollectionBounds(
        start_date=options.start_date,
        end_date=options.end_date,
        max_articles=options.max_articles,
    )
    adapter = get_source_adapter(options.source)
    adapter.rss_url(options.category)
    state = JsonStateStore(options.state)

    if options.command == "collect-remote":
        discovery = _discover_remote(options, bounds)
        collector = HistoricalCollector(state=state, sink=JsonlSink(options.output))
        result = collector.collect_remote(
            options.source,
            options.category,
            discovery.articles,
            _article_fetcher(options),
        )
        print(
            f"discovered={len(discovery.articles)} pages_fetched={discovery.pages_fetched} "
            f"emitted={result.emitted} skipped_committed={result.skipped_committed} "
            f"failed_extraction={result.failed_extraction}",
            file=sys.stderr,
        )
        return 0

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

    remote = subparsers.add_parser(
        "collect-remote",
        help="collect bounded full text from a permission-approved archive",
    )
    _add_common_arguments(remote)
    _add_remote_http_arguments(remote)
    remote.add_argument("--page-size", type=int, default=25)
    remote.add_argument("--max-pages", type=int, default=4)
    remote.add_argument("--output", type=Path, required=True)

    publish_remote = subparsers.add_parser(
        "publish-remote",
        help="poll an approved archive and publish full text to news.raw",
    )
    _add_common_arguments(publish_remote)
    _add_remote_http_arguments(publish_remote)
    publish_remote.add_argument("--page-size", type=int, default=25)
    publish_remote.add_argument("--max-pages", type=int, default=4)
    publish_remote.add_argument("--poll-interval", type=float, required=True)
    publish_remote.add_argument("--max-cycles", type=int)
    publish_remote.add_argument("--brokers", required=True)
    publish_remote.add_argument("--publish-attempts", type=int, default=3)
    publish_remote.add_argument("--ack-timeout", type=float, default=10.0)

    quality = subparsers.add_parser(
        "quality-report", help="summarize a local Bronze JSONL corpus"
    )
    quality.add_argument("--input", type=Path, required=True)
    quality.add_argument("--silver-readback", type=Path)
    quality.add_argument("--output", type=Path)

    indexed = subparsers.add_parser(
        "historical-run-indexed",
        help="commit one fixed indexed campaign task to SeaweedFS landing",
    )
    indexed.add_argument("--tasks-file", type=Path, required=True)
    indexed.add_argument("--task-index", type=int, required=True)
    indexed.add_argument("--endpoint", required=True)
    indexed.add_argument("--bucket", default="se363-lakehouse")

    discovery = subparsers.add_parser(
        "historical-discover-indexed",
        help="run one bounded metadata-only RSS discovery task",
    )
    discovery.add_argument("--tasks-file", type=Path, required=True)
    discovery.add_argument("--task-index", type=int, required=True)
    discovery.add_argument("--endpoint", required=True)
    discovery.add_argument("--bucket", default="se363-lakehouse")
    discovery.add_argument("--user-agent", default="SE363-Coursework/0.3")
    discovery.add_argument("--minimum-interval", type=float, default=1.0)

    crawl = subparsers.add_parser(
        "historical-crawl-indexed",
        help="run one bounded, resumable full-text crawl task into /landing",
    )
    crawl.add_argument("--tasks-file", type=Path, required=True)
    crawl.add_argument("--task-index", type=int, required=True)
    crawl.add_argument("--endpoint", required=True)
    crawl.add_argument("--bucket", default="se363-lakehouse")
    crawl.add_argument("--user-agent", default="SE363-Coursework/0.4 (non-commercial)")
    crawl.add_argument("--minimum-interval", type=float, default=1.0)

    merge = subparsers.add_parser(
        "historical-merge", help="merge selected COMPLETE landing manifests"
    )
    merge.add_argument("--manifest-key", action="append", required=True)
    merge.add_argument("--batch-id", required=True)
    merge.add_argument("--endpoint", required=True)
    merge.add_argument("--bucket", default="se363-lakehouse")
    return parser


def _historical_run_indexed(options: argparse.Namespace) -> int:
    tasks = json.loads(options.tasks_file.read_text(encoding="utf-8"))
    if not isinstance(tasks, list):
        raise TypeError("tasks file must contain an array")
    validate_task_count(tasks)
    task = campaign_task_from_index(tasks, options.task_index)
    store = S3ObjectStore(endpoint_url=options.endpoint, bucket=options.bucket)
    input_path = Path(str(task["input_path"]))
    manifest = commit_jsonl_shard(
        store,
        CampaignConfig(
            source=str(task["source"]),
            run_id=str(task["run_id"]),
            date_from=str(task["date_from"]),
            date_to=str(task["date_to"]),
            historical_cutoff=str(task["historical_cutoff"]),
            collector_version=str(task["collector_version"]),
        ),
        input_path.read_bytes(),
        part_number=int(task.get("part_number", 1)),
    )
    print(manifest.to_json())
    return 0


def _historical_discover_indexed(options: argparse.Namespace) -> int:
    tasks = json.loads(options.tasks_file.read_text(encoding="utf-8"))
    if not isinstance(tasks, list):
        raise TypeError("tasks file must contain an array")
    validate_task_count(tasks)
    task = campaign_task_from_index(tasks, options.task_index)
    categories = task.get("categories")
    if (
        not isinstance(categories, list)
        or not categories
        or not all(isinstance(item, str) and item for item in categories)
    ):
        raise ValueError("metadata task categories must be a non-empty string array")
    if options.minimum_interval < 0:
        raise ValueError("minimum interval must not be negative")
    config = MetadataCampaignConfig(
        source=str(task["source"]),
        run_id=str(task["run_id"]),
        date_from=str(task["date_from"]),
        date_to=str(task["date_to"]),
        historical_cutoff=str(task["historical_cutoff"]),
        collector_version=str(task["collector_version"]),
        max_articles=int(task.get("max_articles", 50)),
    )
    store = S3ObjectStore(endpoint_url=options.endpoint, bucket=options.bucket)
    completed = load_completed_metadata(store, config)
    if completed is not None:
        print(completed.to_json())
        return 0
    adapter = get_source_adapter(config.source)
    fetcher = HttpFetcher(user_agent=options.user_agent)
    feeds: dict[str, bytes] = {}
    for position, category in enumerate(categories):
        if position:
            time.sleep(options.minimum_interval)
        feeds[category] = fetcher.fetch_rss(adapter.rss_url(category))
    manifest = commit_rss_metadata(
        store,
        config,
        feeds,
    )
    print(manifest.to_json())
    return 0


def _historical_crawl_indexed(options: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    tasks = json.loads(options.tasks_file.read_text(encoding="utf-8"))
    if not isinstance(tasks, list):
        raise TypeError("tasks file must contain an array")
    task = campaign_task_from_index(tasks, options.task_index)
    config = FullTextTaskConfig(
        source=str(task["source"]),
        run_id=str(task["run_id"]),
        date_from=str(task["date_from"]),
        date_to=str(task["date_to"]),
        historical_cutoff=str(task["historical_cutoff"]),
        collector_version=str(task["collector_version"]),
        max_articles=int(task.get("max_articles", 200)),
        max_listing_pages=int(task.get("max_listing_pages", 40)),
        start_page=int(task.get("start_page", 1)),
    )
    profile = get_fulltext_profile(config.source)
    store = S3ObjectStore(endpoint_url=options.endpoint, bucket=options.bucket)
    with PoliteSession(
        user_agent=options.user_agent,
        allowed_hosts=profile.allowed_hosts,
        minimum_interval_seconds=options.minimum_interval,
    ) as session:
        manifest, report = run_fulltext_task(store, config, profile, session)
    print(report.to_json())
    if manifest is not None:
        print(manifest.to_json())
    return 0 if report.status in {"COMPLETE", "EMPTY"} else 3


def _historical_merge(options: argparse.Namespace) -> int:
    store = S3ObjectStore(endpoint_url=options.endpoint, bucket=options.bucket)
    manifests = tuple(
        ShardManifest.from_json(store.get_bytes(key).decode())
        for key in options.manifest_key
    )
    result = merge_completed_shards(store, manifests, batch_id=options.batch_id)
    print(result.to_json())
    return 0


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


def _add_remote_http_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--user-agent", default="SE363-Coursework/0.2")
    parser.add_argument("--fetch-workers", type=int, default=2)
    parser.add_argument("--minimum-interval", type=float, default=1.0)
    parser.add_argument("--fetch-attempts", type=int, default=3)
    parser.add_argument("--retry-backoff", type=float, default=1.0)
    parser.add_argument("--maximum-response-bytes", type=int, default=2_000_000)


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


def _discover_remote(options: argparse.Namespace, bounds: CollectionBounds):
    if options.source != "worldbank" or options.category != "vietnamese-press-releases":
        raise ValueError(
            "bounded remote discovery is currently available only for "
            "worldbank/vietnamese-press-releases"
        )
    client = WorldBankSearchClient(
        user_agent=options.user_agent,
        max_attempts=options.fetch_attempts,
        retry_backoff_seconds=options.retry_backoff,
    )
    return WorldBankArchiveDiscovery(fetch_page=client.fetch_page).discover(
        bounds, page_size=options.page_size, max_pages=options.max_pages
    )


def _article_fetcher(options: argparse.Namespace) -> ArticleFetcher:
    return ArticleFetcher(
        http=HttpFetcher(user_agent=options.user_agent),
        max_workers=options.fetch_workers,
        minimum_interval_seconds=options.minimum_interval,
        max_attempts=options.fetch_attempts,
        retry_backoff_seconds=options.retry_backoff,
        maximum_response_bytes=options.maximum_response_bytes,
    )


def _publish_remote(options: argparse.Namespace) -> int:
    bounds = CollectionBounds(
        options.start_date, options.end_date, options.max_articles
    )
    transport = ConfluentKafkaTransport(brokers=options.brokers)
    ingestion = LiveNewsIngestion(
        state=JsonStateStore(options.state),
        producer=NewsRawProducer(
            transport=transport,
            max_attempts=options.publish_attempts,
            acknowledgement_timeout_seconds=options.ack_timeout,
        ),
    )
    fetcher = _article_fetcher(options)
    stop_event = threading.Event()

    def poll_once() -> None:
        discovery = _discover_remote(options, bounds)
        result = ingestion.publish_remote(
            options.source, options.category, discovery.articles, fetcher
        )
        print(
            f"examined={result.examined} published={result.published} "
            f"skipped_acknowledged={result.skipped_acknowledged} "
            f"failed_extraction={result.failed_extraction}",
            file=sys.stderr,
        )

    previous_handlers = _install_signal_handlers(stop_event)
    try:
        PollingLoop(
            poll_once=poll_once,
            close=ingestion.close,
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
