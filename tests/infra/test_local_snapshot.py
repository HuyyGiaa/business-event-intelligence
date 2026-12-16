"""Tests for infra/local/snapshot.py: Delta version lookup and campaign inventory."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "infra" / "local" / "snapshot.py"
_SPEC = importlib.util.spec_from_file_location("local_snapshot", _PATH)
snapshot = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(snapshot)


class FakeStore:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys

    def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(key for key in self.keys if key.startswith(prefix))


def test_delta_version_picks_latest_commit_and_ignores_checkpoints() -> None:
    log = "silver/articles/_delta_log/"
    store = FakeStore([
        f"{log}{0:020d}.json", f"{log}{3:020d}.json", f"{log}{2:020d}.json",
        f"{log}{10:020d}.checkpoint.parquet", f"{log}_last_checkpoint",
    ])
    assert snapshot.delta_version(store, "silver/articles") == 3


def test_delta_version_requires_a_commit() -> None:
    with pytest.raises(RuntimeError):
        snapshot.delta_version(FakeStore([]), "silver/articles")


def test_campaign_inventory_lists_completed_runs_and_batches() -> None:
    store = FakeStore([
        "landing/cafef/cafef-ft-p3-001/manifest.json",
        "landing/cafef/cafef-ft-p3-001/part-0000.jsonl",
        "landing/vnexpress/vnexpress-ft-p3-002/manifest.json",
        "merged/p3-batch-001/articles.jsonl",
        "merged/p3-batch-001/manifest.json",
    ])
    assert snapshot.campaign_inventory(store) == {
        "landing_runs": ["cafef-ft-p3-001", "vnexpress-ft-p3-002"],
        "merge_batches": ["p3-batch-001"],
    }
