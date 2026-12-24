"""Dataset access for Experiment A: Train and Dev of split v1, never Test.

Two sources hold the same records:

* ``repo``: the canonical local files under ``data/phase3`` (full Silver snapshot, all 1,150 annotations).
  Their SHA-256 must equal the digests recorded in the split manifest.
* ``bundle``: a directory written by :func:`write_bundle` with only the Train and Dev articles and
  annotations (no Test text, no Test labels, no other Silver rows). This is what a GPU instance receives;
  each bundle file is checked against ``bundle_manifest.json``.

Nothing here modifies a source file.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_baseline.guard import TestSplitLocked, assert_no_test_articles, assert_split_allowed
from se363_nlp_core.contracts import Article, ArticleAnnotation
from se363_nlp_core.io import iter_jsonl, load_annotations, load_articles, sha256_file

SPLIT_VERSION = "v1"
EXPECTED_SIZES = {"train": 920, "dev": 115}
BUNDLE_MANIFEST = "bundle_manifest.json"


class DataIntegrityError(RuntimeError):
    """A dataset file does not match its recorded digest, or a split contains unexpected ids."""


def repo_root(start: Path | None = None) -> Path:
    """``SE363_REPO_ROOT`` if set, else the nearest ancestor of ``start`` (or the cwd) containing ``.git``."""
    env = os.environ.get("SE363_REPO_ROOT")
    if env:
        return Path(env).resolve()
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".git").exists():
            return candidate
    raise FileNotFoundError("repository root not found: set SE363_REPO_ROOT or run inside the repository")


@dataclass(frozen=True)
class RepoPaths:
    root: Path

    @property
    def articles(self) -> Path:
        return self.root / "data/phase3/dataset/articles.jsonl"

    @property
    def annotations(self) -> Path:
        return self.root / "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl"

    @property
    def splits_dir(self) -> Path:
        return self.root / "data/phase3/splits" / SPLIT_VERSION

    @property
    def split_manifest(self) -> Path:
        return self.splits_dir / "split_manifest.json"

    @property
    def baseline_config(self) -> Path:
        return self.root / "experiments/initial_baseline/configs/baseline_v1_vllm.toml"

    @property
    def a0_baseline_dir(self) -> Path:
        return self.root / "data/phase3/initial_baseline/dev_vllm_bf16"

    def rel(self, path: Path) -> str:
        path = Path(path).resolve()
        return str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path)


@dataclass
class Dataset:
    """Train and Dev records. ``articles`` and ``references`` hold exactly ``train_ids + dev_ids``."""

    source: str
    train_ids: list[str]
    dev_ids: list[str]
    articles: dict[str, Article]
    references: dict[str, ArticleAnnotation]
    groups: dict[str, str]
    hashes: dict[str, str]
    location: str
    notes: list[str] = field(default_factory=list)

    def ids(self, split: str) -> list[str]:
        assert_split_allowed(split)
        return list(self.train_ids if split == "train" else self.dev_ids)

    def subset(self, split: str, limit: int | None = None) -> list[str]:
        """First ``limit`` ids of a split in file order (the splitter writes sorted ids)."""
        ids = self.ids(split)
        return ids if limit is None else ids[:limit]

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "location": self.location,
            "split_version": SPLIT_VERSION,
            "train_articles": len(self.train_ids),
            "dev_articles": len(self.dev_ids),
            "test_articles_loaded": 0,
            "train_ids_sha256": _ids_sha(self.train_ids),
            "dev_ids_sha256": _ids_sha(self.dev_ids),
            "file_sha256": dict(sorted(self.hashes.items())),
            "notes": self.notes,
        }


def _ids_sha(ids: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def _ids(path: Path) -> list[str]:
    return [str(r["article_id"]) for r in iter_jsonl(path)]


def _check(path: Path, expected: str, what: str) -> str:
    actual = sha256_file(path)
    if actual != expected:
        raise DataIntegrityError(f"{what}: sha256 {actual} != recorded {expected} ({path})")
    return actual


def _check_sizes(train: list[str], dev: list[str]) -> None:
    for name, ids in (("train", train), ("dev", dev)):
        if len(ids) != EXPECTED_SIZES[name] or len(set(ids)) != len(ids):
            raise DataIntegrityError(
                f"{name}: {len(ids)} ids ({len(set(ids))} unique), expected {EXPECTED_SIZES[name]}"
            )
    if set(train) & set(dev):
        raise DataIntegrityError("Train and Dev overlap")


def load_repo(root: Path | None = None) -> Dataset:
    """Load Train/Dev from the canonical repository files, verifying every digest first."""
    paths = RepoPaths(root or repo_root())
    manifest = json.loads(paths.split_manifest.read_text(encoding="utf-8"))
    hashes = {
        "articles.jsonl": _check(paths.articles, manifest["inputs"]["articles"]["sha256"], "Silver snapshot"),
        "annotations.jsonl": _check(paths.annotations, manifest["inputs"]["annotations"]["sha256"], "annotations"),
        "split_manifest.json": sha256_file(paths.split_manifest),
    }
    for name in ("train.jsonl", "dev.jsonl", "article_group_mapping.jsonl", "test.jsonl"):
        # test.jsonl holds ids only; it is read solely to prove that no requested id is a Test id.
        hashes[name] = _check(paths.splits_dir / name, manifest["outputs"][name], f"split file {name}")
    train, dev = _ids(paths.splits_dir / "train.jsonl"), _ids(paths.splits_dir / "dev.jsonl")
    _check_sizes(train, dev)
    wanted = set(train) | set(dev)
    assert_no_test_articles(wanted, paths.splits_dir)
    articles_all = load_articles(paths.articles)
    references_all = load_annotations(paths.annotations)
    groups = {
        str(r["article_id"]): str(r["group_id"])
        for r in iter_jsonl(paths.splits_dir / "article_group_mapping.jsonl")
        if str(r["article_id"]) in wanted
    }
    missing = sorted(i for i in wanted if i not in articles_all or i not in references_all or i not in groups)
    if missing:
        raise DataIntegrityError(f"{len(missing)} Train/Dev ids lack an article, annotation or group")
    return Dataset(
        source="repo",
        train_ids=train,
        dev_ids=dev,
        articles={i: articles_all[i] for i in train + dev},
        references={i: references_all[i] for i in train + dev},
        groups=groups,
        hashes=hashes,
        location=paths.rel(paths.root) or ".",
    )


def write_bundle(dataset: Dataset, out_dir: Path, extra_files: dict[str, Path] | None = None) -> dict[str, Any]:
    """Write the Train/Dev-only bundle for an external GPU instance. Refuses to overwrite a bundle."""
    if dataset.source != "repo":
        raise ValueError("a bundle is written from the canonical repository files")
    out_dir = Path(out_dir)
    if (out_dir / BUNDLE_MANIFEST).exists():
        raise FileExistsError(f"bundle already exists: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    ids = dataset.train_ids + dataset.dev_ids

    def dump(name: str, rows: list[dict[str, Any]]) -> None:
        with (out_dir / name).open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    root = repo_root()
    paths = RepoPaths(root)
    wanted = set(ids)
    dump("articles.jsonl", [r for r in iter_jsonl(paths.articles) if str(r["article_id"]) in wanted])
    dump("annotations.jsonl", [r for r in iter_jsonl(paths.annotations) if str(r["article_id"]) in wanted])
    dump("train.jsonl", [{"article_id": i} for i in dataset.train_ids])
    dump("dev.jsonl", [{"article_id": i} for i in dataset.dev_ids])
    dump("article_group_mapping.jsonl", [{"article_id": i, "group_id": dataset.groups[i]} for i in ids])
    files = ["articles.jsonl", "annotations.jsonl", "train.jsonl", "dev.jsonl", "article_group_mapping.jsonl"]
    for name, src in (extra_files or {}).items():
        target = out_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(Path(src).read_bytes())
        files.append(name)
    manifest = {
        "kind": "se363-experiment-a-train-dev-bundle",
        "split_version": SPLIT_VERSION,
        "train_articles": len(dataset.train_ids),
        "dev_articles": len(dataset.dev_ids),
        "test_articles": 0,
        "contains": "Train and Dev articles (title, clean_content, metadata) and their annotations only",
        "source_sha256": dataset.hashes,
        "files": {name: sha256_file(out_dir / name) for name in files},
    }
    (out_dir / BUNDLE_MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    loaded = load_bundle(out_dir)
    if loaded.train_ids != dataset.train_ids or loaded.dev_ids != dataset.dev_ids:
        raise DataIntegrityError("bundle round trip changed the split")
    return manifest


def load_bundle(directory: Path) -> Dataset:
    directory = Path(directory)
    manifest = json.loads((directory / BUNDLE_MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("test_articles") != 0:
        raise TestSplitLocked("bundle manifest does not certify zero Test articles")
    hashes = {
        name: _check(directory / name, digest, f"bundle file {name}") for name, digest in manifest["files"].items()
    }
    train, dev = _ids(directory / "train.jsonl"), _ids(directory / "dev.jsonl")
    _check_sizes(train, dev)
    articles = load_articles(directory / "articles.jsonl")
    references = load_annotations(directory / "annotations.jsonl")
    if set(articles) != set(train) | set(dev) or set(references) != set(articles):
        raise DataIntegrityError("bundle holds articles outside Train/Dev or misses some")
    groups = {str(r["article_id"]): str(r["group_id"]) for r in iter_jsonl(directory / "article_group_mapping.jsonl")}
    return Dataset(
        source="bundle",
        train_ids=train,
        dev_ids=dev,
        articles=articles,
        references=references,
        groups=groups,
        hashes={**{f"source/{k}": v for k, v in manifest["source_sha256"].items()}, **hashes},
        location=str(directory),
    )


def load_dataset(source: str = "auto", bundle_dir: Path | None = None) -> Dataset:
    """``auto``: the bundle in ``SE363_DATA_BUNDLE`` (or ``bundle_dir``) if given, else the repository files."""
    bundle = bundle_dir or (Path(os.environ["SE363_DATA_BUNDLE"]) if os.environ.get("SE363_DATA_BUNDLE") else None)
    if source == "bundle" or (source == "auto" and bundle is not None):
        if bundle is None:
            raise ValueError("source 'bundle' needs bundle_dir or SE363_DATA_BUNDLE")
        return load_bundle(bundle)
    if source not in {"auto", "repo"}:
        raise ValueError(f"unknown data source {source!r}")
    return load_repo()


def gold_mentions(dataset: Dataset, article_id: str, field_name: str) -> list[tuple[int, int, str]]:
    """Gold (start, end, label) spans of one field, sorted."""
    return sorted((m.start, m.end, m.label) for m in dataset.references[article_id].entities if m.field == field_name)
