"""Bounded, metadata-only RSS discovery with immutable evidence and checkpoints."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Self

from se363_collectors.rss import parse_rss
from se363_collectors.sources import get_source_adapter
from se363_contracts.semantics import article_id_for, canonicalize_url

from .campaign import load_checkpoint, save_checkpoint
from .registry import load_source_registry
from .storage import ObjectStore


@dataclass(frozen=True)
class MetadataCampaignConfig:
    """Fixed identity and bounds for one metadata-only source task."""

    source: str
    run_id: str
    date_from: str
    date_to: str
    historical_cutoff: str
    collector_version: str
    max_articles: int = 50

    def __post_init__(self) -> None:
        start = date.fromisoformat(self.date_from)
        end = date.fromisoformat(self.date_to)
        cutoff = datetime.fromisoformat(self.historical_cutoff)
        if start > end:
            raise ValueError("date_from must not be after date_to")
        if cutoff.utcoffset() is None:
            raise ValueError("historical_cutoff must include a timezone offset")
        if not 1 <= self.max_articles <= 50:
            raise ValueError("max_articles must be between 1 and 50")


@dataclass(frozen=True)
class MetadataManifest:
    """Readback-verifiable manifest for metadata that never enters Bronze."""

    source: str
    run_id: str
    records: int
    object_key: str
    sha256: str
    historical_cutoff: str
    date_from: str
    date_to: str
    collector_version: str
    rights_scope: str = "METADATA_DISCOVERY_ONLY"
    status: str = "COMPLETE"

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, value: str) -> Self:
        payload = json.loads(value)
        if not isinstance(payload, dict):
            raise TypeError("metadata manifest must be an object")
        return cls(**payload)


def load_completed_metadata(
    store: ObjectStore, config: MetadataCampaignConfig
) -> MetadataManifest | None:
    """Return verified completed evidence before touching a mutable remote feed."""

    prefix = f"discovery/{config.source}/{config.run_id}"
    manifest_key = f"{prefix}/manifest.json"
    if not store.exists(manifest_key):
        return None
    manifest = MetadataManifest.from_json(store.get_bytes(manifest_key).decode())
    expected_identity = (
        config.source,
        config.run_id,
        config.historical_cutoff,
        config.date_from,
        config.date_to,
        config.collector_version,
    )
    actual_identity = (
        manifest.source,
        manifest.run_id,
        manifest.historical_cutoff,
        manifest.date_from,
        manifest.date_to,
        manifest.collector_version,
    )
    if actual_identity != expected_identity:
        raise FileExistsError(f"completed metadata identity differs: {manifest_key}")
    payload = store.get_bytes(manifest.object_key)
    if hashlib.sha256(payload).hexdigest() != manifest.sha256:
        raise RuntimeError(f"completed metadata checksum differs: {manifest.object_key}")
    if len(payload.splitlines()) != manifest.records:
        raise RuntimeError(f"completed metadata record count differs: {manifest.object_key}")
    checkpoint = load_checkpoint(store, config.source, config.run_id)
    if checkpoint is None or checkpoint.get("status") != "COMPLETE":
        raise RuntimeError(f"completed metadata checkpoint is missing: {manifest_key}")
    return manifest


def commit_rss_metadata(
    store: ObjectStore,
    config: MetadataCampaignConfig,
    feeds: Mapping[str, bytes],
) -> MetadataManifest:
    """Parse approved RSS metadata, bound it, and commit immutable pilot evidence."""

    adapter = get_source_adapter(config.source)
    source_record = next(
        (item for item in load_source_registry() if item.source == config.source), None
    )
    if source_record is None or "discover_metadata" not in source_record.permitted_actions:
        raise PermissionError(f"{config.source} is not approved for discover_metadata")
    if not feeds:
        raise ValueError("metadata task requires at least one RSS feed")

    cutoff = datetime.fromisoformat(config.historical_cutoff)
    start = date.fromisoformat(config.date_from)
    end = date.fromisoformat(config.date_to)
    unique: dict[str, dict[str, Any]] = {}
    for category, payload in feeds.items():
        adapter.rss_url(category)
        for article in parse_rss(payload, source=config.source, category=category):
            if article.published_at is None:
                continue
            published = article.published_at.astimezone(cutoff.tzinfo)
            if published >= cutoff or not start <= published.date() <= end:
                continue
            canonical_url = canonicalize_url(article.url)
            unique.setdefault(
                canonical_url,
                {
                    "article_id": article_id_for(config.source, canonical_url),
                    "canonical_url": canonical_url,
                    "category": category,
                    "original_url": article.url,
                    "processing_disposition": "DISCOVERED_METADATA_ONLY",
                    "published_at": article.published_at.isoformat(),
                    "published_at_raw": article.published_at_raw,
                    "rights_scope": "METADATA_DISCOVERY_ONLY",
                    "source": config.source,
                    "source_item_id": article.source_item_id,
                    "summary": article.summary,
                    "title": article.title,
                },
            )

    selected = sorted(
        unique.values(), key=lambda row: (str(row["published_at"]), str(row["article_id"]))
    )[: config.max_articles]
    if not selected:
        raise ValueError("RSS feeds contained no metadata inside the fixed task bounds")
    payload = b"".join(
        (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode()
        for row in selected
    )
    prefix = f"discovery/{config.source}/{config.run_id}"
    object_key = f"{prefix}/part-00001.jsonl"
    manifest_key = f"{prefix}/manifest.json"
    manifest = MetadataManifest(
        source=config.source,
        run_id=config.run_id,
        records=len(selected),
        object_key=object_key,
        sha256=hashlib.sha256(payload).hexdigest(),
        historical_cutoff=config.historical_cutoff,
        date_from=config.date_from,
        date_to=config.date_to,
        collector_version=config.collector_version,
    )

    if store.exists(manifest_key):
        existing = MetadataManifest.from_json(store.get_bytes(manifest_key).decode())
        if existing != manifest or store.get_bytes(object_key) != payload:
            raise FileExistsError(f"completed metadata discovery differs: {manifest_key}")
        return existing

    store.put_bytes(object_key, payload, if_absent=True)
    if store.get_bytes(object_key) != payload:
        raise RuntimeError(f"uploaded metadata readback differs: {object_key}")
    store.put_bytes(manifest_key, (manifest.to_json() + "\n").encode(), if_absent=True)
    save_checkpoint(
        store,
        config.source,
        config.run_id,
        {
            "historical_cutoff": config.historical_cutoff,
            "manifest_key": manifest_key,
            "records": len(selected),
            "run_id": config.run_id,
            "source": config.source,
            "status": "COMPLETE",
        },
    )
    return manifest
