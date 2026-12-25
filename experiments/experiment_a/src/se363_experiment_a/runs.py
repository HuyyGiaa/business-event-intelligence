"""Standard run directories: ``experiments/outputs/experiment_a/<experiment>/run_<run_id>/``.

```
run_<run_id>/
  config.json  run_manifest.json  SHA256SUMS
  metrics/  predictions/  figures/  checkpoints/  logs/  executed_notebook.ipynb
```

A run directory is never reused: creating an existing run fails unless ``resume=True`` (same run id, used
after an interruption). Artifacts that do not apply to a method are listed under ``not_applicable`` in the
manifest; no placeholder numbers are written."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

from se363_nlp_core.io import sha256_file

SUBDIRS = ("metrics", "predictions", "figures", "checkpoints", "logs")
STATUSES = ("created", "running", "completed", "smoke_completed", "imported", "failed", "interrupted")
PACKAGES = (
    "torch",
    "transformers",
    "tokenizers",
    "gliner",
    "peft",
    "bitsandbytes",
    "pytorch-crf",
    "accelerate",
    "numpy",
    "pandas",
    "matplotlib",
    "vllm",
    "se363-nlp-core",
    "se363-initial-baseline",
    "se363-experiment-a",
)
SOURCE_DIRS = (
    "experiments/experiment_a/src",
    "experiments/experiment_a/configs",
    "experiments/nlp_core/src",
    "experiments/initial_baseline/src",
)


SECRET_PATTERN = re.compile(rb"\bhf_[A-Za-z0-9]{30,}\b")


class SecretLeak(RuntimeError):
    pass


def find_secrets(directory: Path) -> list[str]:
    """Files under ``directory`` (checkpoints excluded) containing a Hugging Face token-like string."""
    hits = []
    for p in sorted(directory.rglob("*")):
        if p.is_file() and "checkpoints" not in p.relative_to(directory).parts and p.stat().st_size < 200_000_000:
            if SECRET_PATTERN.search(p.read_bytes()):
                hits.append(str(p.relative_to(directory)))
    return hits


def portable_paths(text: str) -> str:
    """Repository paths become repo-relative and the home directory becomes ``~`` in run metadata, so that
    reports carry no machine-specific absolute paths."""
    from se363_experiment_a.data import repo_root

    try:
        text = text.replace(str(repo_root()) + "/", "")
    except Exception:  # outside a repository checkout: keep only the home-directory rule
        pass
    return text.replace(str(Path.home()) + "/", "~/")


def outputs_root(root: Path) -> Path:
    return Path(os.environ.get("SE363_OUTPUTS", root / "experiments/outputs")) / "experiment_a"


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id(seed: int | None, config_sha: str, tag: str = "") -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    parts = [stamp, f"s{seed}" if seed is not None else "nos", config_sha[:8]]
    if tag:
        parts.append(tag)
    return "-".join(parts)


def git_state(root: Path) -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    rev = git("rev-parse", "HEAD")
    status = git("status", "--porcelain")
    return {
        "revision": rev,
        "dirty_paths": None if status is None else len(status.splitlines()),
        "note": None if rev else "no git metadata here (copied tree); see source_tree_sha256",
    }


def source_tree_sha256(root: Path, dirs: Iterable[str] = SOURCE_DIRS) -> str:
    """Hash of the code that can change results, independent of git (GPU instances may get a plain copy)."""
    h = hashlib.sha256()
    for d in dirs:
        base = root / d
        for path in sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            h.update(str(path.relative_to(root)).encode())
            h.update(sha256_file(path).encode())
    return h.hexdigest()


def environment() -> dict[str, Any]:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "packages": versions,
        "env": {
            k: os.environ.get(k)
            for k in ("SE363_PROFILE", "SE363_SEED", "SE363_DATA_BUNDLE", "HF_HOME", "CUDA_VISIBLE_DEVICES")
        },
    }


def hardware() -> dict[str, Any]:
    from se363_baseline.hardware import hardware_report

    try:
        return hardware_report()
    except Exception as exc:  # hardware probing must never stop a run; record why it failed
        return {"error": f"{type(exc).__name__}: {exc}"}


class Run:
    def __init__(self, directory: Path, manifest: dict[str, Any]) -> None:
        self.dir = directory
        self.manifest = manifest

    # ------------------------------------------------------------------ creation
    @classmethod
    def create(
        cls,
        root: Path,
        cfg: Mapping[str, Any],
        kind: str,
        run_id: str | None = None,
        resume: bool = False,
        dataset: Mapping[str, Any] | None = None,
        not_applicable: Mapping[str, str] | None = None,
    ) -> Run:
        exp = cfg["experiment"]
        seed = cfg.get("training", {}).get("seed", cfg.get("inference", {}).get("seed"))
        run_id = run_id or new_run_id(seed, cfg["_meta"]["resolved_sha256"], cfg["_meta"]["profile"])
        directory = outputs_root(root) / f"{exp['id']}_{exp['name']}" / f"run_{run_id}"
        if directory.exists() and not resume:
            raise FileExistsError(f"run directory exists (runs are never overwritten): {directory}")
        if resume:
            if not (directory / "run_manifest.json").exists():
                raise FileNotFoundError(f"nothing to resume at {directory}")
            manifest = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
            if manifest["config"]["_meta"]["resolved_sha256"] != cfg["_meta"]["resolved_sha256"]:
                raise ValueError("resume refused: the configuration changed since the run started")
            manifest.setdefault("resumes", []).append(utc_now())
            run = cls(directory, manifest)
            run.set_status("running")
            return run
        for sub in SUBDIRS:
            (directory / sub).mkdir(parents=True, exist_ok=True)
        manifest = {
            "experiment_id": exp["id"],
            "experiment_name": exp["name"],
            "run_id": run_id,
            "kind": kind,
            "profile": cfg["_meta"]["profile"],
            "status": "created",
            "comparable": kind in {"full", "import"},
            "started_at": utc_now(),
            "ended_at": None,
            "seed": seed,
            "git": git_state(root),
            "source_tree_sha256": source_tree_sha256(root),
            "dataset": dict(dataset or {}),
            "model": dict(cfg.get("model", {})),
            "config": dict(cfg),
            "environment": environment(),
            "hardware": hardware(),
            "not_applicable": dict(not_applicable or {}),
            "artifacts": {},
        }
        run = cls(directory, manifest)
        run.write_json("config.json", dict(cfg))
        run.save_manifest()
        return run

    # ------------------------------------------------------------------ writing
    def path(self, rel: str) -> Path:
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_json(self, rel: str, value: Any) -> Path:
        p = self.path(rel)
        text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str)
        p.write_text(portable_paths(text) + "\n", encoding="utf-8")
        return p

    def write_jsonl(self, rel: str, rows: Iterable[Mapping[str, Any]]) -> Path:
        p = self.path(rel)
        with p.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")
        return p

    def append_jsonl(self, rel: str, row: Mapping[str, Any]) -> None:
        with self.path(rel).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")

    def save_manifest(self) -> None:
        self.write_json("run_manifest.json", self.manifest)

    def set_status(self, status: str, **extra: Any) -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        self.manifest["status"] = status
        self.manifest.update(extra)
        if status in {"completed", "smoke_completed", "imported", "failed", "interrupted"}:
            self.manifest["ended_at"] = utc_now()
        self.save_manifest()

    def record(self, key: str, value: Any) -> None:
        self.manifest["artifacts"][key] = value
        self.save_manifest()

    # ------------------------------------------------------------------ closing
    def checksums(self) -> Path:
        """SHA256SUMS of every file except checkpoints (large; their digests are in the manifest)."""
        lines = []
        for path in sorted(p for p in self.dir.rglob("*") if p.is_file()):
            rel = path.relative_to(self.dir)
            if rel.parts[0] == "checkpoints" or rel.name == "SHA256SUMS":
                continue
            lines.append(f"{sha256_file(path)}  {rel.as_posix()}")
        target = self.dir / "SHA256SUMS"
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return target

    def checkpoint_digests(self) -> dict[str, Any]:
        out = {}
        for path in sorted((self.dir / "checkpoints").rglob("*")):
            if path.is_file():
                out[path.relative_to(self.dir).as_posix()] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
        return out

    def close(self, status: str, **extra: Any) -> None:
        self.manifest["checkpoints"] = self.checkpoint_digests()
        self.set_status(status, **extra)
        self.checksums()

    def package(self, include_checkpoints: bool = False) -> Path:
        """``<experiment>/_packages/<run>.tar.gz`` for download from a GPU instance."""
        target = (
            self.dir.parent
            / "_packages"
            / f"{self.dir.name}{'_with_checkpoints' if include_checkpoints else ''}.tar.gz"
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise FileExistsError(target)
        leaked = find_secrets(self.dir)
        if leaked:
            raise SecretLeak(f"credential-like strings in {leaked}: remove them before packaging")

        def keep(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
            parts = Path(info.name).parts
            if not include_checkpoints and len(parts) > 1 and parts[1] == "checkpoints":
                return None
            return info

        with tarfile.open(target, "w:gz") as tar:
            tar.add(self.dir, arcname=self.dir.name, filter=keep)
        (target.parent / f"{target.name}.sha256").write_text(f"{sha256_file(target)}  {target.name}\n")
        return target


def verify_checksums(directory: Path) -> list[str]:
    """Paths whose digest differs from SHA256SUMS (empty list = all good)."""
    bad = []
    for line in (Path(directory) / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, rel = line.split("  ", 1)
        path = Path(directory) / rel
        if not path.exists() or sha256_file(path) != digest:
            bad.append(rel)
    return bad


def list_runs(root: Path) -> list[dict[str, Any]]:
    """Every run manifest under the Experiment A outputs (any status), newest last."""
    out = []
    for manifest in sorted(outputs_root(root).glob("*/run_*/run_manifest.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["_dir"] = str(manifest.parent)
        out.append(data)
    return out


class Timer:
    def __enter__(self) -> Timer:
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self.seconds = round(time.perf_counter() - self.start, 3)
