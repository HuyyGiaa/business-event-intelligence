"""Test-split lock. The development runner refuses the Test split unconditionally."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from se363_nlp_core.io import iter_jsonl

ALLOWED_SPLITS: frozenset[str] = frozenset({"train", "dev"})


class TestSplitLocked(RuntimeError):
    """Raised whenever a development run would touch Test articles."""

    __test__ = False  # not a pytest test class


def assert_split_allowed(split: str) -> None:
    """Only Train (smoke test) and Dev may be run; Test is locked and no flag unlocks it."""
    if split == "test":
        raise TestSplitLocked("the Test split is locked: no inference or evaluation during development")
    if split not in ALLOWED_SPLITS:
        raise ValueError(f"unknown split {split!r}")


def load_split_ids(splits_dir: Path, split: str) -> list[str]:
    """Article ids of an allowed split, in file order (sorted by the splitter)."""
    assert_split_allowed(split)
    return [str(r["article_id"]) for r in iter_jsonl(splits_dir / f"{split}.jsonl")]


def assert_no_test_articles(article_ids: Iterable[str], splits_dir: Path) -> None:
    """Defence in depth: fail if any requested id belongs to the Test split."""
    test_ids = {str(r["article_id"]) for r in iter_jsonl(splits_dir / "test.jsonl")}
    leaked = sorted(set(article_ids) & test_ids)
    if leaked:
        raise TestSplitLocked(f"{len(leaked)} requested articles belong to the locked Test split")
