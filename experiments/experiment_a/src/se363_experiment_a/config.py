"""Experiment configuration: one TOML file per experiment (``configs/aXX_*.toml``).

A file has a base configuration and optional ``[profiles.<name>]`` tables that override it key by key
(``smoke`` for CPU/synthetic smoke tests, ``full`` for the GPU run). The profile is chosen explicitly
(argument or ``SE363_PROFILE``); there is no implicit default for anything that changes results.

``SE363_SEED`` (set by ``run-notebook --seed``) replaces ``training.seed`` and nothing else, for a repeat run of
a trained model with another seed. The configured value and the override are kept in ``_meta.seed_override``,
and the resolved digest (and so the run id) changes with the seed."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import tomllib
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import ENTITY_LABELS

PROFILES = ("smoke", "gpu_smoke", "full")  # gpu_smoke: real checkpoints on the GPU, tiny subset, before full
REQUIRED = {
    "experiment": ("id", "name", "approach", "architecture", "research_question"),
}


class ConfigError(ValueError):
    pass


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def config_sha(cfg: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def apply_seed_override(cfg: dict[str, Any], seed: str | int | None) -> dict[str, Any] | None:
    """Replace ``training.seed`` in place; ``None``/empty leaves the configuration untouched."""
    if seed is None or str(seed).strip() == "":
        return None
    try:
        value = int(str(seed).strip())
    except ValueError as exc:
        raise ConfigError(f"seed override must be an integer, got {seed!r}") from exc
    if value < 0:
        raise ConfigError("seed override must be >= 0")
    if "training" not in cfg or "seed" not in cfg["training"]:
        raise ConfigError("seed override only applies to trained models (no training.seed in this configuration)")
    record = {"configured": cfg["training"]["seed"], "used": value, "source": "SE363_SEED"}
    cfg["training"]["seed"] = value
    return record


def load(path: Path, profile: str | None = None, seed: int | None = None) -> dict[str, Any]:
    """Resolved configuration dict with ``_meta`` (source file, profile, sha256 of the resolved values)."""
    path = Path(path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    profile = profile or os.environ.get("SE363_PROFILE")
    if profile is None:
        raise ConfigError("choose a profile explicitly: 'smoke', 'gpu_smoke' or 'full' (argument or SE363_PROFILE)")
    if profile not in PROFILES:
        raise ConfigError(f"profile must be one of {PROFILES}")
    profiles = raw.pop("profiles", {})
    cfg = deep_merge(raw, profiles.get(profile, {}))
    override = apply_seed_override(cfg, seed if seed is not None else os.environ.get("SE363_SEED"))
    validate(cfg, profile)
    cfg["_meta"] = {"source": str(path), "profile": profile, "resolved_sha256": config_sha(cfg)}
    if override:
        cfg["_meta"]["seed_override"] = override
    return cfg


def validate(cfg: dict[str, Any], profile: str) -> None:
    for table, keys in REQUIRED.items():
        if table not in cfg:
            raise ConfigError(f"missing table [{table}]")
        for key in keys:
            if key not in cfg[table]:
                raise ConfigError(f"missing {table}.{key}")
    labels = cfg.get("labels", {}).get("entity_labels", list(ENTITY_LABELS))
    if tuple(labels) != ENTITY_LABELS:
        raise ConfigError(f"entity labels must be exactly {ENTITY_LABELS}")
    data = cfg.get("data", {})
    for key in ("train_split", "eval_split"):
        if data.get(key, "dev" if key == "eval_split" else "train") == "test":
            raise ConfigError("the Test split is locked")
    if data.get("eval_split", "dev") not in {"dev", "train"}:
        raise ConfigError("eval_split must be dev (or train for train-only calibration)")
    hw = cfg.get("hardware", {})
    if profile in ("full", "gpu_smoke") and hw.get("requires_gpu", True) and hw.get("device", "cuda") != "cuda":
        raise ConfigError(f"the {profile} profile runs on CUDA; CPU is for smoke tests only")
    if profile == "gpu_smoke" and hw.get("requires_gpu", True) and hw.get("allow_cpu"):
        raise ConfigError("gpu_smoke must not allow CPU")
    tr = cfg.get("training")
    if tr:
        for key in ("epochs", "batch_size", "grad_accum", "lr"):
            if key not in tr:
                raise ConfigError(f"missing training.{key}")
            if not (isinstance(tr[key], int | float) and tr[key] > 0):
                raise ConfigError(f"training.{key} must be positive")
        if "seed" not in tr:
            raise ConfigError("training.seed is required (fixed-seed runs)")
    model = cfg.get("model", {})
    if model.get("revision") and len(str(model["revision"])) != 40:
        raise ConfigError("model.revision must be a full 40-character commit id")
