"""Paths, integrity checks and loaders for the annotated dataset and the Dev baseline artifacts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_baseline.config import BaselineConfig, EvalConfig, load_config
from se363_baseline.guard import assert_no_test_articles, assert_split_allowed
from se363_nlp_core.contracts import Article, ArticleAnnotation
from se363_nlp_core.io import iter_jsonl, read_json, sha256_file

ANALYSIS_SPLITS = ("train", "dev")
EXPECTED_EVAL_VERSION = "phase3.18-eval-v3"


class IntegrityError(RuntimeError):
    """An input artifact does not match its manifest or the baseline run it belongs to."""


def repo_root(start: Path | None = None) -> Path:
    """The nearest ancestor containing ``.git`` (works from the notebook directory or the repo root)."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".git").exists():
            return candidate
    raise FileNotFoundError("repository root (.git) not found")


@dataclass(frozen=True)
class Paths:
    root: Path

    def rel(self, path: Path) -> str:
        return str(path.relative_to(self.root))

    @property
    def silver(self) -> Path:
        return self.root / "data/phase3/dataset/articles.jsonl"

    @property
    def silver_manifest(self) -> Path:
        return self.root / "data/phase3/dataset/manifest.json"

    @property
    def annotations(self) -> Path:
        return self.root / "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl"

    @property
    def annotation_manifest(self) -> Path:
        return self.root / "data/phase3/annotations/v0.4-cumulative-1150/cumulative_manifest.json"

    @property
    def splits_dir(self) -> Path:
        return self.root / "data/phase3/splits/v1"

    @property
    def baseline_dir(self) -> Path:
        return self.root / "data/phase3/initial_baseline/dev_vllm_bf16"

    @property
    def baseline_config(self) -> Path:
        return self.root / "experiments/initial_baseline/configs/baseline_v1_vllm.toml"

    @property
    def calibration(self) -> Path:
        return self.root / "data/phase3/initial_baseline/evaluation_calibration_train.json"

    @property
    def protocol(self) -> Path:
        return self.root / "data/phase3/initial_baseline/EVALUATION_PROTOCOL_vi.md"

    @property
    def out_dir(self) -> Path:
        return self.root / "data/phase3/eda/advanced"


def default_paths(start: Path | None = None) -> Paths:
    return Paths(repo_root(start))


def _check(problems: list[str], ok: bool, message: str) -> None:
    if not ok:
        problems.append(message)


def verify_sha256sums(directory: Path) -> list[str]:
    """Problems found when checking ``directory/SHA256SUMS`` (empty list when everything matches)."""
    problems = []
    for line in (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        target = directory / name.strip()
        if not target.exists():
            problems.append(f"missing {target.name}")
        elif sha256_file(target) != digest:
            problems.append(f"checksum mismatch {target.name}")
    return problems


def verify_integrity(paths: Paths) -> dict[str, Any]:
    """Check every input against its manifest and the baseline run manifest; raise on any mismatch."""
    problems: list[str] = []
    silver_sha = sha256_file(paths.silver)
    _check(problems, silver_sha == read_json(paths.silver_manifest)["sha256"], "Silver differs from its manifest")
    ann_manifest = read_json(paths.annotation_manifest)
    ann_sha = sha256_file(paths.annotations)
    _check(problems, ann_sha == ann_manifest["outputs"]["annotations.jsonl"], "annotations differ from manifest")
    _check(problems, ann_manifest["snapshot_sha256"] == silver_sha, "annotations made from another snapshot")
    split_manifest = read_json(paths.splits_dir / "split_manifest.json")
    split_files = {}
    for name, digest in split_manifest["outputs"].items():
        actual = sha256_file(paths.splits_dir / name)
        split_files[name] = actual
        _check(problems, actual == digest, f"split file {name} differs from split manifest")
    _check(problems, split_manifest["inputs"]["annotations"]["sha256"] == ann_sha, "split made from other labels")
    problems += [f"baseline: {p}" for p in verify_sha256sums(paths.baseline_dir)]
    run = read_json(paths.baseline_dir / "run_manifest.json")
    inputs = run["inputs"]
    _check(problems, inputs["annotations_sha256"] == ann_sha, "baseline evaluated against other annotations")
    _check(problems, inputs["source_articles_sha256"] == silver_sha, "baseline built from another snapshot")
    _check(
        problems,
        inputs["split_manifest_sha256"] == sha256_file(paths.splits_dir / "split_manifest.json"),
        "baseline used another split manifest",
    )
    _check(problems, run["split"] == "dev", "baseline run is not the Dev run")
    _check(problems, run["evaluation_version"] == EXPECTED_EVAL_VERSION, "unexpected evaluation version")
    config = load_config(paths.baseline_config, paths.root)
    _check(problems, config.inference_fingerprint() == run["inference_fingerprint"], "config fingerprint differs")
    _check(problems, config.evaluation.version == run["evaluation_version"], "config evaluation version differs")
    if problems:
        raise IntegrityError("; ".join(problems))
    return {
        "silver_sha256": silver_sha,
        "annotations_sha256": ann_sha,
        "split_files_sha256": split_files,
        "baseline_run_id": run["run_id"],
        "baseline_fingerprint": run["inference_fingerprint"],
        "evaluation_version": run["evaluation_version"],
        "baseline_sha256sums": sha256_file(paths.baseline_dir / "SHA256SUMS"),
        "calibration_sha256": sha256_file(paths.calibration),
        "protocol_sha256": sha256_file(paths.protocol),
        "ok": True,
    }


@dataclass
class Context:
    """Train and Dev articles with their references. Test is never loaded."""

    articles: dict[str, Article]
    references: dict[str, ArticleAnnotation]
    split_of: dict[str, str]
    meta: dict[str, dict[str, Any]]
    ids: dict[str, list[str]] = field(default_factory=dict)

    def split_ids(self, split: str) -> list[str]:
        assert_split_allowed(split)
        return self.ids[split]


def _split_rows(paths: Paths, split: str) -> list[dict[str, Any]]:
    assert_split_allowed(split)
    return list(iter_jsonl(paths.splits_dir / f"{split}.jsonl"))


def load_context(paths: Paths, splits: Iterable[str] = ANALYSIS_SPLITS) -> Context:
    """Stream Silver and annotations, keeping only the requested Train/Dev ids (Test rows are skipped
    before parsing). ``assert_no_test_articles`` (baseline guard) re-checks the final id set."""
    rows = {s: _split_rows(paths, s) for s in splits}
    ids = {s: [r["article_id"] for r in rows[s]] for s in rows}
    wanted = {i for v in ids.values() for i in v}
    assert_no_test_articles(wanted, paths.splits_dir)
    split_of = {i: s for s, v in ids.items() for i in v}
    meta = {r["article_id"]: r for v in rows.values() for r in v}
    articles = {}
    for row in iter_jsonl(paths.silver):
        if row["article_id"] in wanted:
            articles[row["article_id"]] = Article.from_row(row)
    references = {}
    for row in iter_jsonl(paths.annotations):
        if row["article_id"] in wanted:
            references[row["article_id"]] = ArticleAnnotation.from_dict(row)
    missing = wanted - articles.keys() | wanted - references.keys()
    if missing:
        raise IntegrityError(f"{len(missing)} split ids have no article or reference")
    return Context(articles, references, split_of, meta, ids)


@dataclass
class Baseline:
    """Dev outputs of the initial baseline (read-only)."""

    config: BaselineConfig
    metrics: dict[str, dict[str, Any]]
    predictions: dict[str, dict[str, dict[str, Any]]]
    article_metrics: dict[str, list[dict[str, Any]]]
    errors: dict[str, list[dict[str, Any]]]
    raw: dict[str, list[dict[str, Any]]]
    runtime: dict[str, Any]
    sessions: list[dict[str, Any]]
    manifest: dict[str, Any]

    @property
    def evaluation(self) -> EvalConfig:
        return self.config.evaluation


def load_baseline(paths: Paths, dev_ids: Iterable[str]) -> Baseline:
    d = paths.baseline_dir
    tasks = ("a0", "b0")
    baseline = Baseline(
        config=load_config(paths.baseline_config, paths.root),
        metrics={t: read_json(d / f"{t}_metrics.json") for t in tasks},
        predictions={t: {r["article_id"]: r for r in iter_jsonl(d / f"{t}_predictions.jsonl")} for t in tasks},
        article_metrics={t: list(iter_jsonl(d / f"{t}_article_metrics.jsonl")) for t in tasks},
        errors={t: list(iter_jsonl(d / f"{t}_error_records.jsonl")) for t in tasks},
        raw={t: list(iter_jsonl(d / f"{t}_raw_outputs.jsonl")) for t in tasks},
        runtime=read_json(d / "runtime_metrics.json"),
        sessions=list(iter_jsonl(d / "sessions.jsonl")),
        manifest=read_json(d / "run_manifest.json"),
    )
    ordered = list(dev_ids)
    expected = set(ordered)
    for task in tasks:
        if set(baseline.predictions[task]) != expected:
            raise IntegrityError(f"{task} predictions do not cover exactly the Dev ids")
        if {r["article_id"] for r in baseline.raw[task]} != expected:
            raise IntegrityError(f"{task} raw outputs do not cover exactly the Dev ids")
    if hashlib.sha256("\n".join(ordered).encode()).hexdigest() != baseline.manifest["article_ids_sha256"]:
        raise IntegrityError("baseline article ids differ from the Dev split")
    return baseline


def json_default(value: Any) -> Any:
    """``json.dumps`` default for numpy/pandas scalars and paths."""
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (set, frozenset, tuple)):
        return sorted(value)
    raise TypeError(f"not JSON serialisable: {type(value)}")


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=json_default) + "\n", encoding="utf-8")
