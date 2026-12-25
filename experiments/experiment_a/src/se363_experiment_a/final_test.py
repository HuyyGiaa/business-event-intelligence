"""The one final Test evaluation of Experiment A, gated by a frozen evaluation manifest.

The development code keeps refusing Test (``se363_baseline.guard`` and :mod:`data` are unchanged). This module
is the only path to Test, and every entry point first checks
``experiments/outputs/experiment_a/_final/frozen_evaluation_manifest.json``: written once, after the Dev-based
model selection, it pins for A00-A08 the run, the model artifact (SHA256SUMS digest) or pretrained revision,
the generation fingerprint of the Qwen models, the seed, the evaluator and the Test split digests. A model,
config or code path that no longer matches is refused.

Order: ``freeze`` → ``segment-test`` (VnCoreNLP, local) → ``test-predict`` (Test text only, never labels; the
Qwen models on a GPU from a text-only ``test-bundle``) → ``test-score`` (local: reference labels + eval-v3).
Outputs: ``_final/test/<ID>/`` (``metrics/`` versioned; ``predictions/`` not, they quote article text)."""

from __future__ import annotations

import copy
import json
import os
import time
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import Article
from se363_nlp_core.io import iter_jsonl, load_annotations, load_articles, sha256_file

from se363_experiment_a.data import RepoPaths

EXPERIMENTS = ("A00", "A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08")
GENERATIVE = {"A00", "A07", "A08"}
TEST_SIZE = 115
FROZEN_NAME = "frozen_evaluation_manifest.json"
TEST_BUNDLE_MANIFEST = "test_bundle_manifest.json"
ARTICLE_FIELDS = ("article_id", "source", "title", "clean_content", "published_at")  # the Article contract


class FrozenManifestError(RuntimeError):
    """The frozen manifest is missing, changed, or does not match what is about to be evaluated."""


def final_dir(root: Path) -> Path:
    from se363_experiment_a.runs import outputs_root

    return outputs_root(root) / "_final"


def test_cache_path(root: Path) -> Path:
    bundle = os.environ.get("SE363_TEST_BUNDLE")
    if bundle:
        return Path(bundle) / "segmentation/vncorenlp_test.jsonl"
    return root / "data/phase3/experiment_a/segmentation/vncorenlp_test.jsonl"


def _rel(root: Path, path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


# ---------------------------------------------------------------------------------------------- Test split
def split_digests(root: Path) -> dict[str, str]:
    """Digests of the Test id file and the annotations, checked against the split manifest."""
    paths = RepoPaths(root)
    manifest = json.loads(paths.split_manifest.read_text(encoding="utf-8"))
    test_sha = sha256_file(paths.splits_dir / "test.jsonl")
    if test_sha != manifest["outputs"]["test.jsonl"]:
        raise FrozenManifestError("test.jsonl differs from the split manifest")
    return {
        "split_manifest.json": sha256_file(paths.split_manifest),
        "test.jsonl": test_sha,
        "articles.jsonl": manifest["inputs"]["articles"]["sha256"],
        "annotations.jsonl": manifest["inputs"]["annotations"]["sha256"],
    }


def test_ids(root: Path) -> list[str]:
    ids = [str(r["article_id"]) for r in iter_jsonl(RepoPaths(root).splits_dir / "test.jsonl")]
    if len(ids) != TEST_SIZE or len(set(ids)) != TEST_SIZE:
        raise FrozenManifestError(f"Test split has {len(ids)} ids, expected {TEST_SIZE}")
    return ids


@dataclass
class TestArticles:
    """Test article text only (no reference labels): what inference may see."""

    ids: list[str]
    articles: dict[str, Article]
    references: dict[str, Any] = field(default_factory=dict)  # stays empty for inference
    source: str = "repo"


def load_test_articles(root: Path, frozen: Mapping[str, Any], bundle: Path | None = None) -> TestArticles:
    bundle = bundle or (Path(os.environ["SE363_TEST_BUNDLE"]) if os.environ.get("SE363_TEST_BUNDLE") else None)
    if bundle is not None:
        manifest = json.loads((Path(bundle) / TEST_BUNDLE_MANIFEST).read_text(encoding="utf-8"))
        if manifest["frozen_manifest_sha256"] != frozen["_sha256"]:
            raise FrozenManifestError("the Test bundle was made for another frozen manifest")
        for name, digest in manifest["files"].items():
            if sha256_file(Path(bundle) / name) != digest:
                raise FrozenManifestError(f"Test bundle file {name} changed")
        ids = json.loads((Path(bundle) / "test_ids.json").read_text())
        articles = load_articles(Path(bundle) / "articles.jsonl")
        source = "test-bundle"
    else:
        digests = split_digests(root)
        if digests != frozen["test_split"]:
            raise FrozenManifestError("Test split digests differ from the frozen manifest")
        if sha256_file(RepoPaths(root).articles) != digests["articles.jsonl"]:
            raise FrozenManifestError("articles.jsonl differs from the split manifest")
        ids = test_ids(root)
        everything = load_articles(RepoPaths(root).articles)
        articles = {i: everything[i] for i in ids}
        source = "repo"
    if len(ids) != TEST_SIZE or set(articles) != set(ids):
        raise FrozenManifestError("Test articles do not match the Test ids")
    return TestArticles(list(ids), articles, source=source)


def load_test_references(root: Path, frozen: Mapping[str, Any]) -> Any:
    """Test articles + reference labels + groups, for scoring only (local, after predictions exist)."""
    from se363_experiment_a.data import Dataset

    digests = split_digests(root)
    if digests != frozen["test_split"]:
        raise FrozenManifestError("Test split digests differ from the frozen manifest")
    paths = RepoPaths(root)
    if sha256_file(paths.annotations) != digests["annotations.jsonl"]:
        raise FrozenManifestError("annotations.jsonl differs from the split manifest")
    ids = test_ids(root)
    arts = load_test_articles(root, frozen)
    refs_all = load_annotations(paths.annotations)
    groups = {
        str(r["article_id"]): str(r["group_id"])
        for r in iter_jsonl(paths.splits_dir / "article_group_mapping.jsonl")
        if str(r["article_id"]) in set(ids)
    }
    return Dataset(
        source="test-frozen",
        train_ids=[],
        dev_ids=[],
        articles=arts.articles,
        references={i: refs_all[i] for i in ids},
        groups=groups,
        hashes=digests,
        location=".",
    )


# ---------------------------------------------------------------------------------------------- generation
def localize_generation_config(
    root: Path,
    source_toml: Path,
    prompt_a0: Path,
    articles_path: Path,
    output_dir: Path,
    model_path: Path | None,
    target: Path,
) -> Any:
    """The Dev generation config with only machine paths replaced (data, output, prompt files, model dir).
    Everything that can change a response stays and is checked through ``inference_fingerprint``."""
    from se363_baseline.config import load_config

    from se363_experiment_a.qwen import dump_toml

    raw = tomllib.loads(Path(source_toml).read_text(encoding="utf-8"))
    cfg = copy.deepcopy(raw)
    baseline_dir = RepoPaths(root).baseline_config.parent.parent
    cfg["data"].update(
        articles=str(articles_path),
        source_articles=str(articles_path),
        output_dir=str(output_dir),
        smoke_output_dir=str(Path(output_dir) / "smoke"),
    )
    b0 = Path(cfg["prompts"]["b0"])
    cfg["prompts"]["b0"] = str(baseline_dir / "prompts" / b0.name)
    cfg["prompts"]["a0"] = str(prompt_a0)
    if model_path is not None:
        cfg["model"]["path"] = str(model_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump_toml(cfg), encoding="utf-8")
    return load_config(target, root)


def generation_source(root: Path, eid: str, run_dir: Path | None) -> tuple[Path, Path]:
    """(generation config, A0 prompt) that produced the Dev predictions."""
    if eid == "A00":
        cfg = RepoPaths(root).baseline_config
        raw = tomllib.loads(cfg.read_text(encoding="utf-8"))
        return cfg, cfg.parent.parent / raw["prompts"]["a0"]
    assert run_dir is not None
    return run_dir / "inputs/baseline_config.toml", run_dir / "inputs/prompt_a0.md"


def generation_fingerprint(root: Path, eid: str, run_dir: Path | None, scratch: Path) -> dict[str, Any]:
    src, prompt = generation_source(root, eid, run_dir)
    model_path = None if eid != "A08" else scratch / "merged_model"
    cfg = localize_generation_config(
        root, src, prompt, scratch / "articles.jsonl", scratch / "out", model_path, scratch / f"{eid}.toml"
    )
    return {
        "source_config": _rel(root, src),
        "source_config_sha256": sha256_file(src),
        "prompt_a0_sha256": sha256_file(prompt),
        "inference_fingerprint": cfg.inference_fingerprint(),
        "model": {"repo": cfg.model.repo, "revision": cfg.model.revision, "files": dict(cfg.model.files or {})},
    }


# ---------------------------------------------------------------------------------------------- freeze
def freeze(root: Path, official: Mapping[str, Mapping[str, str]], selection_report: Path) -> Path:
    """Write the frozen evaluation manifest once. ``official``: ID → {"run_dir": ..., "artifact_dir": ...}."""
    import tempfile

    from se363_experiment_a.artifacts import TRAINED, check_sums
    from se363_experiment_a.evaluation import eval_config
    from se363_experiment_a.runs import git_state, source_tree_sha256, utc_now, verify_checksums

    out_dir = final_dir(root)
    target = out_dir / FROZEN_NAME
    if target.exists():
        raise FileExistsError(f"already frozen (never rewritten): {target}")
    missing = [e for e in EXPERIMENTS if e not in official]
    if missing:
        raise FrozenManifestError(f"no official run for {missing}")
    selection = json.loads(Path(selection_report).read_text(encoding="utf-8"))
    for key in ("champion", "runner_up", "decided_on", "test_seen"):
        if key not in selection:
            raise FrozenManifestError(f"model selection report lacks {key!r}")
    if selection["test_seen"] is not False or selection["decided_on"] != "dev":
        raise FrozenManifestError("model selection must be decided on Dev without Test")
    ev = eval_config(root)
    entries: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for eid in EXPERIMENTS:
            spec = official[eid]
            entry: dict[str, Any] = {}
            run_dir = root / spec["run_dir"] if spec.get("run_dir") else None
            if run_dir is not None:
                manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
                if manifest["experiment_id"] != eid or manifest["status"] not in {"completed", "imported"}:
                    raise FrozenManifestError(f"{eid}: run {run_dir.name} is not a finished {eid} run")
                bad = verify_checksums(run_dir)
                if bad:
                    raise FrozenManifestError(f"{eid}: run files changed: {bad[:5]}")
                summary = json.loads((run_dir / "metrics/summary.json").read_text(encoding="utf-8"))
                entry["run"] = {
                    "run_dir": _rel(root, run_dir),
                    "run_id": manifest["run_id"],
                    "seed": manifest.get("seed"),
                    "status": manifest["status"],
                    "config_resolved_sha256": manifest["config"]["_meta"]["resolved_sha256"],
                    "run_sha256sums": sha256_file(run_dir / "SHA256SUMS"),
                    "dev_strict_micro_f1": summary["dev"]["strict_micro_f1"],
                    "model": manifest.get("model"),
                }
            if eid in TRAINED:
                art = root / spec["artifact_dir"]
                sums = check_sums(art)
                if not sums["passed"]:
                    raise FrozenManifestError(f"{eid}: artifact checksums fail: {sums}")
                record = json.loads((art / "artifact_manifest.json").read_text(encoding="utf-8"))
                if entry.get("run") and record["run_id"] != entry["run"]["run_id"]:
                    raise FrozenManifestError(f"{eid}: artifact is from another run")
                reports = sorted((art / "verification").glob("reload_*.json"))
                passed = [r for r in reports if json.loads(r.read_text()).get("passed")]
                if not passed:
                    raise FrozenManifestError(f"{eid}: no passed reload verification in {art}/verification")
                entry["artifact"] = {
                    "artifact_dir": _rel(root, art),
                    "sha256sums": sha256_file(art / "SHA256SUMS"),
                    "weights_sha256": record["weights"]["sha256"],
                    "verifications_passed": [r.name for r in passed],
                }
            if eid in GENERATIVE:
                entry["generation"] = generation_fingerprint(root, eid, run_dir, Path(tmp))
            if eid == "A05":
                entry["pretrained"] = {k: entry["run"]["model"].get(k) for k in ("repo", "revision")}
            entries[eid] = entry
    frozen = {
        "kind": "se363-experiment-a-frozen-evaluation-manifest",
        "frozen_at": utc_now(),
        "rule": "written once after Dev-based model selection; Test is evaluated only with these models",
        "official_runs_policy": "seed-2 retraining runs are official for A01-A04 and A06; the seed-319 runs "
        "are kept as historical; A00, A05, A07, A08 keep their Dev runs",
        "model_selection": {
            "report": _rel(root, Path(selection_report)),
            "report_sha256": sha256_file(Path(selection_report)),
            "champion": selection["champion"],
            "runner_up": selection["runner_up"],
        },
        "evaluation": {
            "version": ev.version,
            "config": _rel(root, RepoPaths(root).baseline_config),
            "config_sha256": sha256_file(RepoPaths(root).baseline_config),
        },
        "test_split": split_digests(root),
        "test_articles": TEST_SIZE,
        "experiments": entries,
        "code": {"git": git_state(root), "source_tree_sha256": source_tree_sha256(root)},
        "reference_label_status": "LLM-generated reference annotations (prelabels), not independently "
        "human-verified gold",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(frozen, indent=2, ensure_ascii=False, sort_keys=True, default=str) + "\n"
    target.write_text(text, encoding="utf-8")
    (out_dir / f"{FROZEN_NAME}.sha256").write_text(f"{sha256_file(target)}  {FROZEN_NAME}\n")
    return target


def load_frozen(root: Path, path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else final_dir(root) / FROZEN_NAME
    if not path.exists():
        raise FrozenManifestError(f"Test is locked: no frozen evaluation manifest at {path}")
    recorded = (path.parent / f"{path.name}.sha256").read_text().split()[0]
    actual = sha256_file(path)
    if actual != recorded:
        raise FrozenManifestError("the frozen evaluation manifest changed after freezing")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    frozen["_sha256"] = actual
    return frozen


def check_entry(root: Path, frozen: Mapping[str, Any], eid: str, artifact_override: Path | None = None) -> dict:
    """Re-verify that what is about to run is exactly what was frozen."""
    from se363_experiment_a.artifacts import check_sums

    entry = frozen["experiments"][eid]
    art = entry.get("artifact")
    if art:
        directory = artifact_override or root / art["artifact_dir"]
        if sha256_file(directory / "SHA256SUMS") != art["sha256sums"] or not check_sums(directory)["passed"]:
            raise FrozenManifestError(f"{eid}: model artifact differs from the frozen one")
    return entry


# ---------------------------------------------------------------------------------------------- bundle
def write_test_bundle(root: Path, frozen: Mapping[str, Any], out_dir: Path) -> dict[str, Any]:
    """Test article text for GPU generation (A00, A07, A08): the Article fields only, no reference labels."""
    out_dir = Path(out_dir)
    if (out_dir / TEST_BUNDLE_MANIFEST).exists():
        raise FileExistsError(out_dir)
    arts = load_test_articles(root, frozen, bundle=None)
    out_dir.mkdir(parents=True, exist_ok=True)
    wanted = set(arts.ids)
    with (out_dir / "articles.jsonl").open("w", encoding="utf-8") as h:
        for row in iter_jsonl(RepoPaths(root).articles):
            if str(row["article_id"]) in wanted:
                h.write(json.dumps({k: row.get(k) for k in ARTICLE_FIELDS}, ensure_ascii=False, sort_keys=True) + "\n")
    (out_dir / "test_ids.json").write_text(json.dumps(arts.ids) + "\n")
    files = ["articles.jsonl", "test_ids.json"]
    manifest = {
        "kind": "se363-experiment-a-test-inference-bundle",
        "test_articles": len(arts.ids),
        "contains": f"Test article fields {list(ARTICLE_FIELDS)} only; no reference annotations",
        "annotations": None,
        "frozen_manifest_sha256": frozen["_sha256"],
        "files": {name: sha256_file(out_dir / name) for name in files},
    }
    (out_dir / TEST_BUNDLE_MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def segment_test(root: Path, frozen: Mapping[str, Any]) -> dict[str, Any]:
    """VnCoreNLP segmentation of the Test text into its own cache (local; Java). No labels involved."""
    from se363_experiment_a.adapters.word_tagging import VnCoreNLPSegmenter
    from se363_experiment_a.pipeline import VNCORENLP_COMMIT

    arts = load_test_articles(root, frozen)
    seg = VnCoreNLPSegmenter(
        root / f"data/models/vncorenlp/{VNCORENLP_COMMIT}/VnCoreNLP-1.2.jar", test_cache_path(root)
    )
    seg.segment([(a, f, arts.articles[a].text(f)) for a in arts.ids for f in ("title", "clean_content")])
    return {"cache": _rel(root, test_cache_path(root)), "sha256": sha256_file(test_cache_path(root)), **seg.report()}


# ---------------------------------------------------------------------------------------------- predict
def _out(root: Path, eid: str) -> Path:
    return final_dir(root) / "test" / eid


def predict(
    root: Path, eid: str, device_name: str, frozen_path: Path | None = None, merged_model: Path | None = None
) -> dict[str, Any]:
    """Test predictions of one frozen model (no reference labels are loaded)."""
    import torch

    from se363_experiment_a.runs import utc_now

    frozen = load_frozen(root, frozen_path)
    entry = check_entry(root, frozen, eid)
    out = _out(root, eid)
    pred_path = out / "predictions/test_predictions.jsonl"
    if pred_path.exists():
        raise FileExistsError(f"Test predictions exist (never overwritten): {pred_path}")
    (out / "predictions").mkdir(parents=True, exist_ok=True)
    (out / "metrics").mkdir(parents=True, exist_ok=True)
    arts = load_test_articles(root, frozen)
    info: dict[str, Any] = {
        "experiment_id": eid,
        "frozen_manifest_sha256": frozen["_sha256"],
        "started_at": utc_now(),
        "device": device_name,
        "articles": len(arts.ids),
        "data_source": arts.source,
        "reference_labels_loaded": False,
    }
    t0 = time.time()
    if eid in GENERATIVE:
        preds, extra = _generate(root, eid, entry, arts, out, merged_model)
        info.update(extra)
        timing: list[dict[str, Any]] = []
    else:
        from se363_experiment_a.artifacts import load_gliner_model, load_model, predict_articles

        device = torch.device(device_name)
        if eid == "A05":
            cfg = json.loads((root / entry["run"]["run_dir"] / "config.json").read_text())
            recipe = load_gliner_model(None, cfg, arts, device)
        else:
            art = root / entry["artifact"]["artifact_dir"]
            cfg = json.loads((art / "config.json").read_text())
            recipe = load_gliner_model(art, cfg, arts, device) if eid == "A06" else load_model(art, device)
        cache = test_cache_path(root) if cfg["adapter"]["segmenter"] == "vncorenlp" else None
        preds, timing = predict_articles(recipe, cfg, arts, arts.ids, root, device, cache)
        if cache is not None:
            info["segmentation_cache_sha256"] = sha256_file(cache)
    info["seconds"] = round(time.time() - t0, 1)
    with pred_path.open("w", encoding="utf-8") as h:
        for a in arts.ids:
            h.write(json.dumps(preds[a], ensure_ascii=False, sort_keys=True) + "\n")
    if timing:
        with (out / "metrics/test_latency.jsonl").open("w", encoding="utf-8") as h:
            for row in timing:
                h.write(json.dumps(row, sort_keys=True) + "\n")
    info["predictions_sha256"] = sha256_file(pred_path)
    info["ended_at"] = utc_now()
    (out / "metrics/test_prediction_run.json").write_text(
        json.dumps(info, indent=2, sort_keys=True, default=str) + "\n"
    )
    return info


def _generate(
    root: Path, eid: str, entry: Mapping[str, Any], arts: TestArticles, out: Path, merged_model: Path | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """vLLM generation with the frozen Dev generation config (paths localized, fingerprint must match)."""
    from se363_baseline.backend import create_backend
    from se363_baseline.runner import CheckpointStore, build_predictions, run_task

    run_dir = root / entry["run"]["run_dir"] if entry.get("run") else None
    src, prompt = generation_source(root, eid, run_dir)
    articles_path = (
        Path(os.environ["SE363_TEST_BUNDLE"]) / "articles.jsonl"
        if os.environ.get("SE363_TEST_BUNDLE")
        else (RepoPaths(root).articles)
    )
    if eid == "A08" and merged_model is None:
        raise FrozenManifestError("A08 needs --merged-model (re-merged and digest-verified adapter)")
    config = localize_generation_config(
        root, src, prompt, articles_path, out / "predictions", merged_model, out / "inputs/generation_config.toml"
    )
    want = entry["generation"]["inference_fingerprint"]
    if config.inference_fingerprint() != want:
        raise FrozenManifestError(f"{eid}: generation fingerprint differs from the frozen one")
    backend = create_backend(config)
    articles = [arts.articles[a] for a in arts.ids]
    store = CheckpointStore(out / "predictions/a0_raw_outputs_test.jsonl", config.inference_fingerprint())
    rows = run_task(config, backend, articles, "a0", store, f"{eid}-test", f"{eid}-test")
    preds = {p["article_id"]: p for p in build_predictions(articles, rows, "a0")}
    meta = backend.metadata() if hasattr(backend, "metadata") else {}
    gen = [r for r in rows if r.get("seconds") is not None]
    return preds, {
        "inference_fingerprint": want,
        "chunks": len(rows),
        "engine": meta,
        "generation_seconds_sum": round(sum(float(r["seconds"]) for r in gen), 1) if gen else None,
    }


# ---------------------------------------------------------------------------------------------- score
def score(root: Path, eid: str, frozen_path: Path | None = None) -> dict[str, Any]:
    """eval-v3 of the stored Test predictions against the reference labels (local)."""
    from se363_experiment_a.evaluation import eval_config, evaluate, headline, strict_macro_prf
    from se363_experiment_a.runs import utc_now

    frozen = load_frozen(root, frozen_path)
    out = _out(root, eid)
    target = out / "metrics/test_metrics.json"
    if target.exists():
        raise FileExistsError(f"Test already scored (never overwritten): {target}")
    run_info = json.loads((out / "metrics/test_prediction_run.json").read_text())
    pred_path = out / "predictions/test_predictions.jsonl"
    if (
        run_info["frozen_manifest_sha256"] != frozen["_sha256"]
        or sha256_file(pred_path) != run_info["predictions_sha256"]
    ):
        raise FrozenManifestError(f"{eid}: Test predictions do not belong to this frozen manifest")
    ev = eval_config(root)
    if ev.version != frozen["evaluation"]["version"]:
        raise FrozenManifestError("evaluator version changed since freezing")
    ds = load_test_references(root, frozen)
    ids = test_ids(root)
    preds = {r["article_id"]: r for r in iter_jsonl(pred_path)}
    metrics, rows, errors = evaluate(preds, ds, ids, ev)
    result = {
        "evaluation_version": ev.version,
        "split": "test",
        "experiment_id": eid,
        "frozen_manifest_sha256": frozen["_sha256"],
        "scored_at": utc_now(),
        **metrics,
    }
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True, default=str) + "\n")
    with (out / "metrics/test_article_metrics.jsonl").open("w", encoding="utf-8") as h:
        for row in rows:
            h.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")
    with (out / "predictions/test_error_records.jsonl").open("w", encoding="utf-8") as h:
        for row in errors:
            h.write(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + "\n")
    summary = {"experiment_id": eid, "test": {**headline(metrics), **strict_macro_prf(metrics)}, "articles": len(ids)}
    (out / "metrics/test_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    manifest = {
        "experiment_id": eid,
        "split": "test",
        "articles": len(ids),
        "frozen_manifest_sha256": frozen["_sha256"],
        "frozen_entry": frozen["experiments"][eid],
        "evaluation": frozen["evaluation"],
        "prediction_run": run_info,
        "scored_at": result["scored_at"],
        "note": "predictions/ quote article text and stay local; metrics/ are shareable",
    }
    (out / "test_run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True, default=str) + "\n")
    from se363_experiment_a.runs import Run

    Run(out, {}).checksums()  # SHA256SUMS over metrics, predictions, inputs and the manifest
    return summary


def test_summary_rows(root: Path, ids: Sequence[str] = EXPERIMENTS) -> list[dict[str, Any]]:
    rows = []
    for eid in ids:
        p = _out(root, eid) / "metrics/test_summary.json"
        if p.exists():
            rows.append(json.loads(p.read_text()))
    return rows


# ---------------------------------------------------------------------------------------------- notebook
def notebook_report(root: Path, eid: str) -> str:
    """Markdown for the "Final evaluation" section of an experiment notebook (read-only).

    Reads the frozen manifest, the preserved model artifact and the frozen Test result if they exist;
    a smoke or not-yet-frozen run only gets an explanation.
    """
    path = final_dir(root) / FROZEN_NAME
    if not path.exists():
        return "Chưa có frozen evaluation manifest: Test chưa được mở (đúng quy trình trước Model Selection)."
    frozen = json.loads(path.read_text(encoding="utf-8"))
    entry = frozen["experiments"].get(eid)
    if entry is None:
        return f"{eid} không có trong frozen manifest."
    run = entry.get("run") or {}
    lines = [
        f"**Run chính thức (frozen {frozen['frozen_at']}):** `{run.get('run_dir', 'n/a')}`.",
        f"- Seed: {run.get('seed', 'n/a')}; Dev strict micro F1 {run.get('dev_strict_micro_f1', 'n/a')}.",
    ]
    art = entry.get("artifact")
    if art:
        lines.append(
            f"- Model artifact (gitignored, không commit): `{art['artifact_dir']}`; "
            f"SHA256SUMS `{art['sha256sums'][:16]}…`; reload verification đạt: "
            f"{', '.join(art.get('verifications_passed', []))}."
        )
    if entry.get("generation"):
        g = entry["generation"]
        lines.append(
            f"- Generation config cố định: fingerprint `{g['inference_fingerprint'][:16]}…`, "
            f"model {g['model']['repo']}@{str(g['model']['revision'])[:12]}."
        )
    summ = final_dir(root) / "test" / eid / "metrics/test_summary.json"
    if summ.exists():
        t = json.loads(summ.read_text(encoding="utf-8"))["test"]
        info_p = summ.parent / "test_prediction_run.json"
        info = json.loads(info_p.read_text(encoding="utf-8")) if info_p.exists() else {}
        lines += [
            "",
            f"**Test (115 bài, chỉ báo cáo, không dùng để chọn hay chỉnh):** strict micro P/R/F1 = "
            f"{t['strict_micro_precision']:.4f} / {t['strict_micro_recall']:.4f} / **{t['strict_micro_f1']:.4f}**"
            + (
                f" (95% CI {t['strict_micro_f1_ci_low']:.4f}–{t['strict_micro_f1_ci_high']:.4f})"
                if t.get("strict_micro_f1_ci_low") is not None
                else ""
            )
            + f"; strict macro F1 {t['strict_macro_f1']:.4f}.",
            "- F1 theo nhãn: "
            + ", ".join(f"{lab} {t[lab + '_f1']:.3f}" for lab in ("COMPANY", "PERSON", "LOCATION", "MONEY"))
            + ".",
            f"- Dự đoán Test trên {info.get('device', 'n/a')} trong {info.get('seconds', 'n/a')} s; kết quả ở "
            f"`experiments/outputs/experiment_a/_final/test/{eid}/`.",
        ]
    else:
        lines += ["", "Chưa có kết quả Test cho thực nghiệm này."]
    lines += [
        "",
        "**Tái lập:** `se363-exp-a verify-artifact <artifact>` (nạp lại và so dự đoán Dev), "
        f"`se363-exp-a test-predict {eid}` rồi `se363-exp-a test-score {eid}` "
        "(frozen manifest được kiểm tra trước khi chạy).",
    ]
    return "\n".join(lines)
