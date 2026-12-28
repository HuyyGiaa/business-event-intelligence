"""Run directories of Experiment B: ``experiments/outputs/experiment_b/<ID>_<name>/run_<run_id>/``.

Same layout, manifest, checksums and packaging as Experiment A (:class:`se363_experiment_a.runs.Run` is
reused unchanged); only the outputs root and the hashed source directories differ."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from se363_experiment_a import runs as runs_a
from se363_experiment_a.runs import Run, environment, git_state, hardware, new_run_id, source_tree_sha256, utc_now

SOURCE_DIRS = (
    "experiments/experiment_b/src",
    "experiments/experiment_b/configs",
    "experiments/experiment_b/prompts",
    "experiments/experiment_a/src",
    "experiments/nlp_core/src",
    "experiments/initial_baseline/src",
)
PACKAGES = (*runs_a.PACKAGES, "se363-experiment-b", "se363-dataset-split")


def outputs_root(root: Path) -> Path:
    return Path(os.environ.get("SE363_OUTPUTS", root / "experiments/outputs")) / "experiment_b"


def create_run(
    root: Path,
    cfg: Mapping[str, Any],
    kind: str,
    run_id: str | None = None,
    resume: bool = False,
    dataset: Mapping[str, Any] | None = None,
    not_applicable: Mapping[str, str] | None = None,
) -> Run:
    """A new run directory (never overwritten), or the existing one when ``resume`` with the same config."""
    exp = cfg["experiment"]
    seed = cfg.get("training", {}).get("seed", cfg.get("inference", {}).get("seed"))
    run_id = run_id or new_run_id(seed, cfg["_meta"]["resolved_sha256"], cfg["_meta"]["profile"])
    directory = outputs_root(root) / f"{exp['id']}_{exp['name']}" / f"run_{run_id}"
    if directory.exists() and not resume:
        raise FileExistsError(f"run directory exists (runs are never overwritten): {directory}")
    if resume:
        manifest_path = directory / "run_manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"nothing to resume at {directory}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["config"]["_meta"]["resolved_sha256"] != cfg["_meta"]["resolved_sha256"]:
            raise ValueError("resume refused: the configuration changed since the run started")
        manifest.setdefault("resumes", []).append(utc_now())
        run = Run(directory, manifest)
        run.set_status("running")
        return run
    for sub in runs_a.SUBDIRS:
        (directory / sub).mkdir(parents=True, exist_ok=True)
    env = environment()
    from importlib import metadata

    for name in PACKAGES:
        try:
            env["packages"][name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            env["packages"][name] = None
    manifest = {
        "experiment_id": exp["id"],
        "experiment_name": exp["name"],
        "run_id": run_id,
        "kind": kind,
        "profile": cfg["_meta"]["profile"],
        "status": "created",
        "comparable": kind == "full",
        "started_at": utc_now(),
        "ended_at": None,
        "seed": seed,
        "git": git_state(root),
        "source_tree_sha256": source_tree_sha256(root, SOURCE_DIRS),
        "dataset": dict(dataset or {}),
        "model": dict(cfg.get("model", {})),
        "config": dict(cfg),
        "environment": env,
        "hardware": hardware(),
        "not_applicable": dict(not_applicable or {}),
        "artifacts": {},
    }
    run = Run(directory, manifest)
    run.write_json("config.json", dict(cfg))
    run.save_manifest()
    return run


def list_runs(root: Path) -> list[dict[str, Any]]:
    out = []
    for manifest in sorted(outputs_root(root).glob("*/run_*/run_manifest.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["_dir"] = str(manifest.parent)
        out.append(data)
    return out
