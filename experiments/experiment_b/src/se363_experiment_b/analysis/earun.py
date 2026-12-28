"""Run directory of the Experiment B error analysis, separate from the experiment runs:

```
experiments/outputs/error_analysis/experiment_b/run_<run_id>/
  run_manifest.json  config.json  SHA256SUMS
  metrics/  tables/  figures/  reviews/  notebooks/  logs/
  reviews/local/  notebooks/local/      # contain article text: git-ignored, never pushed
```

The notebooks share one run: the runner (``se363-exp-b error-analysis``) creates it, passes its id in
``SE363_EA_RUN_ID``, executes the notebooks into ``notebooks/`` and closes the run (manifest + SHA256SUMS).
A notebook started by hand without the variable opens a new run of its own. Reuses Experiment A's
:class:`~se363_experiment_a.runs.Run` (writing, checksums, status) unchanged."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from se363_experiment_a.runs import Run, environment, git_state, new_run_id, source_tree_sha256, utc_now
from se363_nlp_core.io import sha256_file

from se363_experiment_b.runs import SOURCE_DIRS

SUBDIRS = ("metrics", "tables", "figures", "reviews/local", "notebooks/local", "logs")
NOTEBOOKS = (
    "01_model_comparison",
    "02_event_error_analysis",
    "03_participant_evidence_analysis",
    "04_qualitative_error_analysis",
    "05_improvement_hypotheses",
    "06_posthoc_b08_b09",
    "07_extension_bx01_bx02",
)
NOTEBOOK_DIR = "experiments/notebooks/error_analysis/experiment_b"
CONFIG = {
    "experiment": {"id": "EA-B", "name": "error_analysis_experiment_b"},
    "scope": (
        "Experiment B Dev results only (B00-B07, B05-R; post-hoc B08/B09 vs B06 in notebook 06); CPU; "
        "no training, no inference, no Test"
    ),
    "split": "dev",
    "qualitative_sample": {"cases": 24, "rule": "sha256(category|article_id) order within each category"},
}


def ea_root(root: Path) -> Path:
    return Path(os.environ.get("SE363_OUTPUTS", Path(root) / "experiments/outputs")) / "error_analysis/experiment_b"


def _config() -> dict[str, Any]:
    text = json.dumps(CONFIG, sort_keys=True)
    return {**CONFIG, "_meta": {"profile": "analysis", "resolved_sha256": hashlib.sha256(text.encode()).hexdigest()}}


def create(root: Path, dataset_info: dict[str, Any] | None = None) -> Run:
    cfg = _config()
    run_id = new_run_id(None, cfg["_meta"]["resolved_sha256"], "analysis")
    directory = ea_root(root) / f"run_{run_id}"
    if directory.exists():
        raise FileExistsError(directory)
    for sub in SUBDIRS:
        (directory / sub).mkdir(parents=True, exist_ok=True)
    manifest = {
        "experiment_id": "EA-B",
        "experiment_name": "error_analysis_experiment_b",
        "run_id": run_id,
        "kind": "analysis",
        "profile": "analysis",
        "status": "running",
        "started_at": utc_now(),
        "ended_at": None,
        "git": git_state(root),
        "source_tree_sha256": source_tree_sha256(root, SOURCE_DIRS),
        "dataset": dict(dataset_info or {}),
        "config": cfg,
        "environment": environment(),
        "test_access": "none: only Train/Dev files are loaded (load_repo asserts no Test id); no Test prediction",
        "inputs": {},
        "notebooks": {},
        "missing_or_not_applicable": {},
        "artifacts": {},
    }
    run = Run(directory, manifest)
    run.write_json("config.json", cfg)
    run.save_manifest()
    return run


def open_run(root: Path, dataset_info: dict[str, Any] | None = None) -> Run:
    """The run named by ``SE363_EA_RUN_ID`` (set by the runner), else a new one."""
    rid = os.environ.get("SE363_EA_RUN_ID")
    if not rid:
        return create(root, dataset_info)
    directory = ea_root(root) / f"run_{rid}"
    manifest = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
    return Run(directory, manifest)


def reload(run: Run) -> Run:
    """Re-read the manifest (several notebooks update it in turn)."""
    return Run(run.dir, json.loads((run.dir / "run_manifest.json").read_text(encoding="utf-8")))


def note(run: Run, section: str, key: str, value: Any) -> Run:
    run = reload(run)
    run.manifest.setdefault(section, {})[key] = value
    run.save_manifest()
    return run


def record_inputs(run: Run, systems: dict[str, Any], root: Path) -> Run:
    inputs = {}
    for eid, s in systems.items():
        inputs[eid] = {
            "run_id": s.run_id,
            "kind": s.kind,
            "variant": s.variant,
            "post_hoc": s.post_hoc,
            **{
                k: {"path": v, "sha256": sha256_file(Path(root) / v)} if (Path(root) / v).is_file() else {"path": v}
                for k, v in s.sources.items()
            },
        }
    return note(run, "inputs", "systems", inputs)
