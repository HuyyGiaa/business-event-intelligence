"""Bounded, resumable full-text crawl task for one publisher and one date range.

Flow: listing pages -> article URLs -> article page -> verified extraction ->
P0 Bronze record -> immutable landing shard via :func:`commit_jsonl_shard`.
Progress is checkpointed under ``checkpoints/<source>/<run_id>/state.json`` so a
restarted pod resumes instead of refetching, and URLs already landed by earlier
runs of the same source are skipped without a request.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

from se363_contracts.semantics import article_id_for, canonicalize_url, content_hash_for

from se363_collectors.bronze import validate_bronze
from se363_collectors.extraction import FullTextPermissionError
from se363_collectors.fulltext import ArticleRejected, FullTextProfile, RejectReason
from se363_collectors.http import (
    FetchError,
    PageNotFound,
    RobotsDenied,
    SourceBlocked,
)

from .campaign import CampaignConfig, commit_jsonl_shard, load_checkpoint, save_checkpoint
from .manifest import ShardManifest
from .storage import ObjectStore

LOGGER = logging.getLogger(__name__)
_CHECKPOINT_EVERY = 10
_OLD_STREAK_LIMIT = 15


class HtmlSession(Protocol):
    """Subset of :class:`se363_collectors.http.PoliteSession` used by the task."""

    requests: int

    def get_html(self, url: str) -> tuple[str, str]: ...


@dataclass(frozen=True)
class FullTextTaskConfig:
    """Fixed identity and hard bounds for one full-text crawl task."""

    source: str
    run_id: str
    date_from: str
    date_to: str
    historical_cutoff: str
    collector_version: str
    max_articles: int = 200
    max_listing_pages: int = 40
    start_page: int = 1
    max_fetch_errors: int = 25

    def __post_init__(self) -> None:
        self.campaign()  # identity/date/cutoff validation shared with landing commits
        if not 1 <= self.max_articles <= 400:
            raise ValueError("max_articles must be between 1 and 400")
        if not 1 <= self.max_listing_pages <= 200:
            raise ValueError("max_listing_pages must be between 1 and 200")
        if not 1 <= self.start_page <= 2000:
            raise ValueError("start_page must be between 1 and 2000")
        if not 1 <= self.max_fetch_errors <= 100:
            raise ValueError("max_fetch_errors must be between 1 and 100")

    def campaign(self) -> CampaignConfig:
        return CampaignConfig(
            source=self.source,
            run_id=self.run_id,
            date_from=self.date_from,
            date_to=self.date_to,
            historical_cutoff=self.historical_cutoff,
            collector_version=self.collector_version,
        )


@dataclass
class CrawlReport:
    """Per-run evidence; distinct reject reasons are never merged into one count."""

    source: str
    run_id: str
    status: str = "IN_PROGRESS"
    listing_pages_fetched: int = 0
    last_listing: dict[str, int] = field(default_factory=dict)
    discovered_urls: int = 0
    skipped_already_landed: int = 0
    fetched_articles: int = 0
    fulltext_valid: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    http_requests: int = 0
    earliest_published: str | None = None
    latest_published: str | None = None
    stop_reason: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


def landed_identities(store: ObjectStore, source: str, run_id: str) -> tuple[set[str], set[str]]:
    """Return canonical URLs and content hashes already landed by other runs."""

    urls: set[str] = set()
    hashes: set[str] = set()
    for key in store.list_prefix(f"landing/{source}/"):
        if not key.endswith("/manifest.json") or key == f"landing/{source}/{run_id}/manifest.json":
            continue
        manifest = ShardManifest.from_json(store.get_bytes(key).decode())
        for reference in manifest.objects:
            for line in store.get_bytes(reference.key).splitlines():
                record = json.loads(line)
                urls.add(canonicalize_url(str(record["original_url"])))
                if record.get("content_hash"):
                    hashes.add(str(record["content_hash"]))
    return urls, hashes


def run_fulltext_task(
    store: ObjectStore,
    config: FullTextTaskConfig,
    profile: FullTextProfile,
    session: HtmlSession,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> tuple[ShardManifest | None, CrawlReport]:
    """Crawl within the task bounds, then commit one immutable landing shard."""

    if profile.source != config.source:
        raise ValueError("profile source differs from task source")
    manifest_key = f"landing/{config.source}/{config.run_id}/manifest.json"
    report_key = f"reports/fulltext/{config.source}/{config.run_id}.json"
    if store.exists(manifest_key):
        manifest = ShardManifest.from_json(store.get_bytes(manifest_key).decode())
        report = CrawlReport(**json.loads(store.get_bytes(report_key)))
        LOGGER.info("source=%s run=%s already COMPLETE; no network", config.source, config.run_id)
        return manifest, report

    state = load_checkpoint(store, config.source, config.run_id) or {}
    if state and state.get("status") != "IN_PROGRESS":
        raise RuntimeError(f"unexpected checkpoint status for {config.run_id}: {state}")
    report = CrawlReport(**state["report"]) if state else CrawlReport(config.source, config.run_id)
    template_index = int(state.get("template_index", 0))
    page = int(state.get("page", config.start_page if profile.is_paginated(0) else 1))
    queue: list[str] = list(state.get("queue", []))
    seen: set[str] = set(state.get("seen", []))
    records: list[dict[str, Any]] = list(state.get("records", []))
    run_hashes = {str(record["content_hash"]) for record in records}
    old_streak = int(state.get("old_streak", 0))
    fetch_errors = int(state.get("fetch_errors", 0))
    landed_urls, landed_hashes = landed_identities(store, config.source, config.run_id)
    rejected = Counter(report.rejected)
    start = date.fromisoformat(config.date_from)
    end = date.fromisoformat(config.date_to)
    cutoff = datetime.fromisoformat(config.historical_cutoff)
    processed_since_checkpoint = 0

    def checkpoint() -> None:
        report.rejected = dict(sorted(rejected.items()))
        report.http_requests = state.get("http_requests", 0) + session.requests
        save_checkpoint(
            store,
            config.source,
            config.run_id,
            {
                "status": "IN_PROGRESS",
                "source": config.source,
                "run_id": config.run_id,
                "historical_cutoff": config.historical_cutoff,
                "template_index": template_index,
                "page": page,
                "queue": queue,
                "seen": sorted(seen),
                "records": records,
                "old_streak": old_streak,
                "fetch_errors": fetch_errors,
                "http_requests": report.http_requests,
                "report": asdict(report),
            },
        )

    def advance_template() -> bool:
        nonlocal template_index, page, old_streak
        template_index += 1
        old_streak = 0
        if template_index >= len(profile.listing_templates):
            return False
        page = config.start_page if profile.is_paginated(template_index) else 1
        return True

    try:
        while len(records) < config.max_articles:
            if not queue:
                if template_index >= len(profile.listing_templates):
                    report.stop_reason = "listing_templates_exhausted"
                    break
                if report.listing_pages_fetched >= config.max_listing_pages:
                    report.stop_reason = "listing_page_budget"
                    break
                if old_streak >= _OLD_STREAK_LIMIT:
                    if not advance_template():
                        report.stop_reason = "listing_templates_exhausted"
                        break
                    continue
                listing_url = profile.listing_url(template_index, page)
                try:
                    html, final_url = session.get_html(listing_url)
                    links = profile.article_links(html, final_url)
                except (PageNotFound, FullTextPermissionError):
                    # A missing page or a redirect off the source (VnExpress sends deep
                    # pagination to its search host) ends this listing template.
                    links = []
                report.listing_pages_fetched += 1
                report.last_listing = {"template_index": template_index, "page": page}
                new_links = [link for link in links if canonicalize_url(link) not in seen]
                for link in new_links:
                    seen.add(canonicalize_url(link))
                report.discovered_urls += len(new_links)
                fresh = [link for link in new_links if canonicalize_url(link) not in landed_urls]
                report.skipped_already_landed += len(new_links) - len(fresh)
                queue.extend(fresh)
                LOGGER.info(
                    "source=%s run=%s listing=%s links=%d new=%d queued=%d",
                    config.source, config.run_id, listing_url, len(links), len(new_links),
                    len(fresh),
                )
                if not new_links or not profile.is_paginated(template_index):
                    if not advance_template() and not queue:
                        report.stop_reason = "listing_templates_exhausted"
                        break
                else:
                    page += 1
                checkpoint()
                continue

            url = queue.pop(0)
            outcome = _crawl_article(
                url, profile, session, config, start, end, cutoff, clock,
                run_hashes | landed_hashes,
            )
            processed_since_checkpoint += 1
            if isinstance(outcome, dict):
                report.fetched_articles += 1
                records.append(outcome)
                run_hashes.add(str(outcome["content_hash"]))
                old_streak = 0
            else:
                reason, fetched, older = outcome
                report.fetched_articles += int(fetched)
                rejected[reason.value] += 1
                if reason is RejectReason.FETCH_ERROR:
                    fetch_errors += 1
                    if fetch_errors >= config.max_fetch_errors:
                        report.stop_reason = "fetch_error_budget"
                        break
                if older:
                    # Listing pages are newest-first: a run of articles older than the
                    # task range ends this listing template.
                    old_streak += 1
                    if old_streak >= _OLD_STREAK_LIMIT:
                        queue.clear()
                elif reason is not RejectReason.OUT_OF_RANGE:
                    old_streak = 0
            if processed_since_checkpoint >= _CHECKPOINT_EVERY:
                checkpoint()
                processed_since_checkpoint = 0
        else:
            report.stop_reason = "max_articles"
    except SourceBlocked as error:
        rejected[RejectReason.BLOCKED.value] += 1
        report.stop_reason = f"blocked: {error}"
        LOGGER.warning("source=%s run=%s stopped: %s", config.source, config.run_id, error)

    report.fulltext_valid = len(records)
    dates = sorted(str(record["published_at_raw"]) for record in records)
    report.earliest_published = dates[0] if dates else None
    report.latest_published = dates[-1] if dates else None
    report.status = "BLOCKED" if report.stop_reason and report.stop_reason.startswith(
        "blocked"
    ) else "COMPLETE"
    checkpoint()
    if not records:
        report.status = "EMPTY" if report.status == "COMPLETE" else report.status
        store.put_bytes(report_key, (report.to_json() + "\n").encode(), if_absent=False)
        return None, report

    records.sort(key=lambda record: (str(record["published_at_raw"]), str(record["original_url"])))
    payload = b"".join(
        (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode()
        for record in records
    )
    manifest = commit_jsonl_shard(store, config.campaign(), payload, part_number=1)
    store.put_bytes(report_key, (report.to_json() + "\n").encode(), if_absent=False)
    return manifest, report


def _crawl_article(
    url: str,
    profile: FullTextProfile,
    session: HtmlSession,
    config: FullTextTaskConfig,
    start: date,
    end: date,
    cutoff: datetime,
    clock: Callable[[], datetime],
    known_hashes: set[str],
) -> dict[str, Any] | tuple[RejectReason, bool, bool]:
    """Return a validated Bronze record or (reason, fetched, older_than_range)."""

    try:
        html, final_url = session.get_html(url)
    except RobotsDenied:
        return RejectReason.ROBOTS_DENIED, False, False
    except SourceBlocked:
        raise
    except PageNotFound:
        return RejectReason.NOT_FOUND, False, False
    except FullTextPermissionError:
        return RejectReason.OFF_HOST_REDIRECT, False, False
    except FetchError as error:
        LOGGER.warning("source=%s run=%s fetch_error %s", config.source, config.run_id, error)
        return RejectReason.FETCH_ERROR, False, False
    try:
        article = profile.extract(html)
    except ArticleRejected as error:
        LOGGER.info("source=%s run=%s reject %s %s", config.source, config.run_id, url, error)
        return error.reason, True, False
    published_local = article.published_at.astimezone(cutoff.tzinfo)
    if article.published_at >= cutoff or published_local.date() > end:
        return RejectReason.OUT_OF_RANGE, True, False
    if published_local.date() < start:
        return RejectReason.OUT_OF_RANGE, True, True
    content_hash = content_hash_for(article.title, article.content)
    if content_hash in known_hashes:
        return RejectReason.DUPLICATE, True, False
    canonical_url = canonicalize_url(url)
    collected = clock().astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    record = {
        "ingestion_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{config.run_id}|{canonical_url}")),
        "source": config.source,
        "source_item_id": article_id_for(config.source, canonical_url),
        "original_url": url if final_url == url else final_url,
        "raw_title": article.title,
        "raw_content": article.content,
        "raw_html": None,
        "raw_object_uri": None,
        "published_at_raw": article.published_at_raw,
        "collected_at": collected,
        "content_hash": content_hash,
        "collector_version": config.collector_version,
        "schema_version": "1.0.0",
        "ingestion_timestamp": collected,
    }
    validate_bronze(record)
    return record
