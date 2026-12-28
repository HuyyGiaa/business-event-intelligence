"""Experiment B configuration: one TOML per experiment (``configs/bXX_*.toml``) with ``smoke`` / ``gpu_smoke`` /
``full`` profiles, loaded with Experiment A's validating loader. Experiment B has exactly one official seed per
configuration (training seed 2, Qwen sampling seed 318): a seed override is refused."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from se363_experiment_a import config as config_a
from se363_experiment_a.config import ConfigError

EXPERIMENTS = ("B00", "B01", "B02", "B03", "B04", "B05", "B06", "B07")
# Post-hoc repair of B05 after its Dev result (owner 2026-12-28): one run, same hyperparameters, outside B00-B07.
REPAIRS = ("B05R",)
# Post-hoc exploratory experiments on top of the B06 refit adapter, proposed after the Dev error analysis (owner
# 2026-12-28): one configuration each, independent of each other, outside B00-B07.
POSTHOC = ("B08", "B09")
POSTHOC_VARIANTS = ("chunked", "recovery")
# Experiment B Extension, exploratory study after the Final Test (owner 2026-12-28): Train and Dev only, one
# configuration each, one seed; never candidates of the (closed) model selection.
EXTENSION = ("BX01", "BX02")
METHOD_KINDS = ("import", "prompting", "sft_vit5", "sft_qwen", "posthoc_b06", "bx01_verify", "bx02_type_qlora")
VARIANTS = ("zero_shot", "fewshot_fixed", "fewshot_retrieval", "ner_assisted", "evidence_first")
TRAINING_SEED = 2
SAMPLING_SEED = 318
# Fixed by the owner (2026-12-27); a config that differs is refused.
FIXED_TRAINING = {
    "B05": {"epochs": 30, "patience": 4, "lr": 1e-4, "seed": TRAINING_SEED},
    "B06": {"epochs": 12, "patience": 3, "lr": 1e-4, "seed": TRAINING_SEED},
    "B05R": {"epochs": 30, "patience": 4, "lr": 1e-4, "seed": TRAINING_SEED},
}


def config_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "configs"


def config_path(experiment_id: str) -> Path:
    matches = sorted(config_dir().glob(f"{experiment_id.lower()}_*.toml"))
    if len(matches) != 1:
        raise ConfigError(f"expected one config for {experiment_id}, found {[m.name for m in matches]}")
    return matches[0]


def load(experiment_id_or_path: str | Path, profile: str | None = None) -> dict[str, Any]:
    if os.environ.get("SE363_SEED"):
        raise ConfigError("Experiment B uses one official seed per configuration: SE363_SEED is not allowed")
    path = Path(experiment_id_or_path)
    if not path.suffix:
        path = config_path(str(experiment_id_or_path))
    cfg = config_a.load(path, profile)
    validate(cfg)
    return cfg


def validate(cfg: dict[str, Any]) -> None:
    eid = cfg["experiment"]["id"]
    if eid not in EXPERIMENTS + REPAIRS + POSTHOC + EXTENSION:
        raise ConfigError(f"unknown experiment id {eid}")
    method = cfg.get("method", {})
    kind = method.get("kind")
    if kind not in METHOD_KINDS:
        raise ConfigError(f"method.kind must be one of {METHOD_KINDS}")
    if kind == "prompting" and method.get("variant") not in VARIANTS:
        raise ConfigError(f"method.variant must be one of {VARIANTS}")
    if kind == "posthoc_b06":
        if eid not in POSTHOC or method.get("variant") not in POSTHOC_VARIANTS:
            raise ConfigError(f"{eid}: posthoc_b06 is for {POSTHOC} with a variant in {POSTHOC_VARIANTS}")
        if not cfg.get("experiment", {}).get("post_hoc"):
            raise ConfigError(f"{eid}: post-hoc experiments must say post_hoc = true")
    if eid in EXTENSION:
        if kind != {"BX01": "bx01_verify", "BX02": "bx02_type_qlora"}[eid]:
            raise ConfigError(f"{eid}: wrong method.kind {kind!r}")
        if not cfg.get("experiment", {}).get("post_hoc") or not cfg["experiment"].get("extension"):
            raise ConfigError(f"{eid}: extension experiments must say post_hoc = true and extension = true")
    profile = cfg["_meta"]["profile"]
    if eid in FIXED_TRAINING and profile == "full":
        tr = cfg.get("training", {})
        for key, want in FIXED_TRAINING[eid].items():
            if tr.get(key) != want:
                raise ConfigError(f"{eid}: training.{key} = {tr.get(key)!r}, fixed value is {want!r}")
        if tr.get("selection") != "val_loss":
            raise ConfigError(f"{eid}: selection must be val_loss on inner-val")
    if kind in ("prompting", "sft_qwen", "posthoc_b06", "bx01_verify", "bx02_type_qlora") and profile != "smoke":
        if cfg.get("inference", {}).get("seed") != SAMPLING_SEED:
            raise ConfigError(f"{eid}: inference.seed must be {SAMPLING_SEED} (B00 sampling seed)")
    for split in cfg.get("data", {}).get("eval_splits", []):
        if split not in ("inner_val", "dev"):
            raise ConfigError("eval_splits may only name inner_val and dev (Test is locked)")
