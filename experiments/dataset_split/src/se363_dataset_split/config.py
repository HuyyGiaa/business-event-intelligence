"""Typed, validated split configuration loaded from TOML."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SPLITS: tuple[str, ...] = ("train", "dev", "test")


class ConfigError(ValueError):
    """The configuration is incomplete or inconsistent."""


@dataclass(frozen=True)
class LeakageConfig:
    title_char_cosine: float
    content_cosine: float
    content_cosine_near_date: float
    near_date_hours: float
    event_signal_hours: float
    event_signal_content_cosine: float
    max_component_size: int


@dataclass(frozen=True)
class SplitConfig:
    version: str
    articles: Path
    annotations: Path
    record_manifest: Path
    owner_review_record: Path
    expectations: dict[str, Any]
    leakage: LeakageConfig
    output_dir: Path
    seed: int
    targets: dict[str, int]
    search_iterations: int
    raw: dict[str, Any]


def _require(table: dict[str, Any], key: str, where: str) -> Any:
    if key not in table:
        raise ConfigError(f"missing {where}.{key}")
    return table[key]


def load_config(path: Path, repo_root: Path) -> SplitConfig:
    """Load and validate the TOML config; relative paths resolve against ``repo_root``."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    inputs = _require(raw, "inputs", "")
    split = _require(raw, "split", "")
    leak = _require(raw, "leakage", "")
    targets = {k: int(v) for k, v in _require(split, "targets", "split").items()}
    if set(targets) != set(SPLITS) or any(v <= 0 for v in targets.values()):
        raise ConfigError("split.targets must give positive sizes for train, dev and test")
    leakage = LeakageConfig(**{k: leak[k] for k in LeakageConfig.__dataclass_fields__})
    for name in (
        "title_char_cosine",
        "content_cosine",
        "content_cosine_near_date",
        "event_signal_content_cosine",
    ):
        if not 0 < getattr(leakage, name) <= 1:
            raise ConfigError(f"leakage.{name} must be in (0, 1]")
    config = SplitConfig(
        version=str(_require(raw, "version", "")),
        articles=repo_root / _require(inputs, "articles", "inputs"),
        annotations=repo_root / _require(inputs, "annotations", "inputs"),
        record_manifest=repo_root / _require(inputs, "record_manifest", "inputs"),
        owner_review_record=repo_root / _require(inputs, "owner_review_record", "inputs"),
        expectations=dict(raw.get("expectations", {})),
        leakage=leakage,
        output_dir=repo_root / _require(split, "output_dir", "split"),
        seed=int(_require(split, "seed", "split")),
        targets=targets,
        search_iterations=int(split.get("search_iterations", 20000)),
        raw=raw,
    )
    for p in (config.articles, config.annotations, config.record_manifest, config.owner_review_record):
        if not p.is_file():
            raise ConfigError(f"input file not found: {p}")
    return config
