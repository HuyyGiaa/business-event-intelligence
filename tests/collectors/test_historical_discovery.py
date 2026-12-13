"""Fail-closed metadata discovery for the five-source pilot campaign."""

from __future__ import annotations

import json

import pytest

from se363_collectors.historical.discovery import (
    MetadataCampaignConfig,
    commit_rss_metadata,
)


class MemoryObjectStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None:
        if if_absent and key in self.objects and self.objects[key] != value:
            raise FileExistsError(key)
        self.objects[key] = value

    def exists(self, key: str) -> bool:
        return key in self.objects

    def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(sorted(key for key in self.objects if key.startswith(prefix)))


RSS = b"""<?xml version='1.0' encoding='UTF-8'?>
<rss version='2.0'><channel><title>Business</title>
  <item><guid>a</guid><title>Before cutoff</title>
    <link>https://baodautu.vn/before-d1.html</link>
    <description>Business summary A</description>
    <pubDate>Sat, 12 Dec 2026 22:00:00 +0700</pubDate></item>
  <item><guid>b</guid><title>At cutoff</title>
    <link>https://baodautu.vn/at-d2.html</link>
    <description>Business summary B</description>
    <pubDate>Sun, 13 Dec 2026 00:00:00 +0700</pubDate></item>
  <item><guid>c</guid><title>Old item</title>
    <link>https://baodautu.vn/old-d3.html</link>
    <description>Business summary C</description>
    <pubDate>Tue, 01 Dec 2026 10:00:00 +0700</pubDate></item>
</channel></rss>"""


def _config(**changes: object) -> MetadataCampaignConfig:
    values = {
        "source": "baodautu",
        "run_id": "baodautu-pilot-001",
        "date_from": "2026-12-01",
        "date_to": "2026-12-12",
        "historical_cutoff": "2026-12-13T00:00:00+07:00",
        "collector_version": "0.3.0",
        "max_articles": 50,
    }
    values.update(changes)
    return MetadataCampaignConfig(**values)


def test_metadata_commit_filters_cutoff_and_replays_without_mutation() -> None:
    """Catch post-cutoff metadata entering the pilot or replay changing evidence."""

    store = MemoryObjectStore()
    first = commit_rss_metadata(store, _config(), {"kinh-doanh": RSS})
    before = dict(store.objects)
    second = commit_rss_metadata(store, _config(), {"kinh-doanh": RSS})

    assert second == first
    assert store.objects == before
    assert first.records == 2
    rows = [
        json.loads(line)
        for line in store.get_bytes(
            "discovery/baodautu/baodautu-pilot-001/part-00001.jsonl"
        ).splitlines()
    ]
    assert [row["title"] for row in rows] == ["Old item", "Before cutoff"]
    assert {row["processing_disposition"] for row in rows} == {
        "DISCOVERED_METADATA_ONLY"
    }
    assert all("content" not in row for row in rows)
    assert json.loads(
        store.get_bytes("checkpoints/baodautu/baodautu-pilot-001/state.json")
    )["status"] == "COMPLETE"


def test_metadata_commit_rejects_unregistered_or_non_metadata_source() -> None:
    """Catch a task bypassing the audited source registry."""

    store = MemoryObjectStore()
    with pytest.raises(PermissionError, match="discover_metadata"):
        commit_rss_metadata(store, _config(source="worldbank"), {"kinh-doanh": RSS})
    with pytest.raises(ValueError, match="unsupported source"):
        commit_rss_metadata(store, _config(source="unknown"), {"kinh-doanh": RSS})
    assert store.objects == {}


def test_metadata_commit_deduplicates_urls_across_category_feeds() -> None:
    """Catch one article appearing twice when feeds overlap."""

    store = MemoryObjectStore()
    manifest = commit_rss_metadata(
        store,
        _config(max_articles=1),
        {"kinh-doanh": RSS, "dau-tu-tai-chinh": RSS},
    )

    assert manifest.records == 1
