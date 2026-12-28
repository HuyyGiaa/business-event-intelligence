"""Train/Dev data for Experiment B (never Test) and the local assets built from Train only.

The records come from Experiment A's loaders (repository files with digests checked against the split
manifest, or the Train/Dev-only GPU bundle). Experiment B adds *assets*, all derived without Test:

* ``inner_split_v1.json``: grouped Train -> inner-train / inner-val (see :mod:`.inner_split`);
* ``demos_v1.json``: the three fixed B02 demonstrations and the B03 retrieval choice per target article;
* ``ner_candidates_dev_v1.json``: COMPANY predictions of the frozen A06 model on Dev (B04).

Locally they live in ``data/phase3/experiment_b/assets``; on a GPU instance in ``<bundle>/experiment_b``.
Each asset carries its own sha256 in ``assets_manifest.json``, checked when it is loaded."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from se363_baseline.guard import TestSplitLocked
from se363_experiment_a.data import DataIntegrityError, Dataset, load_dataset, repo_root
from se363_nlp_core.io import sha256_file

ASSETS_MANIFEST = "assets_manifest.json"
INNER_SPLIT = "inner_split_v1.json"
DEMOS = "demos_v1.json"
NER_CANDIDATES = "ner_candidates_dev_v1.json"
VIT5_TOKENS = "vit5_added_tokens_v1.json"
EVAL_SPLITS = ("inner_val", "dev")


def assets_dir(root: Path | None = None) -> Path:
    bundle = os.environ.get("SE363_DATA_BUNDLE")
    if bundle:
        return Path(bundle) / "experiment_b"
    return (root or repo_root()) / "data/phase3/experiment_b/assets"


def ids_sha(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()


def write_asset(directory: Path, name: str, value: Any) -> str:
    """Write one asset (never overwriting different content) and record its digest in the assets manifest."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    text = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise FileExistsError(f"{path} exists with different content (assets are never overwritten)")
    path.write_text(text, encoding="utf-8")
    manifest_path = directory / ASSETS_MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"files": {}}
    manifest["files"][name] = sha256_file(path)
    manifest["test_articles"] = 0
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return manifest["files"][name]


def read_asset(name: str, root: Path | None = None) -> dict[str, Any]:
    directory = assets_dir(root)
    manifest = json.loads((directory / ASSETS_MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("test_articles") != 0:
        raise TestSplitLocked("assets manifest does not certify zero Test articles")
    path = directory / name
    want = manifest["files"].get(name)
    if want is None or sha256_file(path) != want:
        raise DataIntegrityError(f"asset {name}: digest differs from {ASSETS_MANIFEST}")
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class DataB:
    dataset: Dataset
    inner_train: list[str]
    inner_val: list[str]
    inner_manifest: dict[str, Any]

    def ids(self, split: str) -> list[str]:
        if split == "inner_train":
            return list(self.inner_train)
        if split == "inner_val":
            return list(self.inner_val)
        if split == "train":
            return self.dataset.ids("train")
        if split == "dev":
            return self.dataset.ids("dev")
        if split == "test":
            raise TestSplitLocked("the Test split is locked for Experiment B until the frozen manifest exists")
        raise ValueError(f"unknown split {split!r}")


def load_inner_split(dataset: Dataset, root: Path | None = None) -> tuple[list[str], list[str], dict[str, Any]]:
    manifest = read_asset(INNER_SPLIT, root)
    inner_train, inner_val = list(manifest["inner_train"]), list(manifest["inner_val"])
    train = set(dataset.train_ids)
    if set(inner_train) | set(inner_val) != train or set(inner_train) & set(inner_val):
        raise DataIntegrityError("inner split is not a partition of Train")
    if ids_sha(dataset.train_ids) != manifest["train_ids_sha256"]:
        raise DataIntegrityError("inner split was built from a different Train id list")
    groups_train = {dataset.groups[i] for i in inner_train}
    if groups_train & {dataset.groups[i] for i in inner_val}:
        raise DataIntegrityError("a leakage group crosses inner-train and inner-val")
    return inner_train, inner_val, manifest


def load(source: str = "auto", root: Path | None = None) -> DataB:
    dataset = load_dataset(source)
    inner_train, inner_val, manifest = load_inner_split(dataset, root)
    return DataB(dataset, inner_train, inner_val, manifest)
