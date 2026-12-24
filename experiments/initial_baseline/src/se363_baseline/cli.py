"""Command line of the Phase 3.18 baseline.

``preflight``      tokenizer, Qwen3 chat template, context budget and full-text coverage (no model, no GPU)
``smoke``          run A0/B0 on the first N Train articles (configuration check)
``run``            run A0 and/or B0 on Dev, resumable (``--task a0|b0|all``)
``finalize``       rebuild predictions from raw responses (no model), evaluate, write every report file
``export-bundle``  write the minimal inference bundle for the GPU host (code, configs, prompts, split ids,
                   Train-smoke + Dev article texts; no annotations, no Test texts, no full Silver)
``checksums``      write or verify SHA256SUMS of an output directory
``verify-model``   verify the pinned model files
``inspect``        annotation-free summary of raw outputs and checkpoint reuse (GPU host)

The Test split is locked: ``--split test`` is rejected before anything is loaded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
import sys
import tarfile
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from se363_nlp_core.chunking import assert_full_coverage
from se363_nlp_core.contracts import Article
from se363_nlp_core.io import dumps_line, iter_jsonl, load_annotations, load_articles, read_json, sha256_file

from se363_baseline.config import TASKS, BaselineConfig, load_config
from se363_baseline.evaluation import evaluate_a0, evaluate_b0
from se363_baseline.guard import assert_no_test_articles, assert_split_allowed, load_split_ids
from se363_baseline.hardware import GpuMemorySampler, hardware_report, package_versions, peak_rss_mb
from se363_baseline.prompting import render, user_message
from se363_baseline.runner import (
    CheckpointStore,
    build_predictions,
    plan_article,
    run_task,
    write_json_strict,
    write_jsonl_strict,
)
from se363_baseline.system_metrics import cost_metrics, resource_metrics, task_metrics

LOG = logging.getLogger("se363.baseline")
DETERMINISM = (
    "best-effort: seeded sampling (Qwen3 non-thinking parameters, fixed seed per request); vLLM batch "
    "composition, kernels and hardware and llama.cpp builds and thread counts can change outputs, so "
    "bitwise reproducibility is not guaranteed; predictions are rebuilt deterministically from raw responses"
)
SMOKE = "smoke"


def repo_root() -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if out.returncode == 0 and out.stdout.strip():
        return Path(out.stdout.strip())
    # The GPU bundle is not a git checkout: the experiment directory sits at <root>/experiments/<name>.
    return Path(__file__).resolve().parents[4]


def git_state(root: Path) -> dict[str, Any]:
    def git(*args: str) -> str:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        return out.stdout if out.returncode == 0 else ""

    return {
        "git_revision": git("rev-parse", "HEAD").strip() or None,
        "git_status": git("status", "--short").splitlines(),
    }


def model_config_record(config: BaselineConfig) -> dict[str, Any]:
    """Deterministic model/runtime record from the config (engine metadata is kept per session)."""
    return {
        "model_name": config.model.name,
        "repo": config.model.repo,
        "revision": config.model.revision,
        "filename": config.model.filename or None,
        "file_sha256": config.model.sha256 or None,
        "files": config.model.files or None,
        "quantization": config.model.quantization,
        "license": config.model.license,
        "backend": config.runtime.backend,
        "tokenizer": "HF tokenizer of the same snapshot (vLLM)"
        if config.runtime.backend == "vllm"
        else "tokenizer embedded in the GGUF file (llama.cpp)",
        "context_window_tokens": config.runtime.n_ctx,
        "runtime": dict(config.raw["runtime"]),
        "vllm": dict(config.raw.get("vllm", {})) or None,
        "generation": dict(config.raw["generation"]),
        "chunking": dict(config.raw["chunking"]),
        "thinking_mode": "non-thinking (assistant turn starts with an empty <think></think> block)",
        "prompts": {
            t: {
                "path": str(config.prompts[t].relative_to(config.source_path.parent.parent)),
                "version": config.prompt_versions[t],
                "sha256": config.prompt_sha256(t),
            }
            for t in TASKS
        },
        "inference_fingerprint": config.inference_fingerprint(),
        "engine_metadata": "per inference session in sessions.jsonl",
    }


def split_ids(config: BaselineConfig, split: str) -> list[str]:
    if split == SMOKE:
        return sorted(load_split_ids(config.splits_dir, "train"))[: config.smoke_articles]
    return load_split_ids(config.splits_dir, split)


def output_dir(config: BaselineConfig, split: str) -> Path:
    return config.smoke_output_dir if split == SMOKE else config.output_dir


def guard(config: BaselineConfig, split: str, ids: Sequence[str]) -> None:
    assert_split_allowed("train" if split == SMOKE else split)
    assert_no_test_articles(ids, config.splits_dir)


def load_subset(config: BaselineConfig, ids: Sequence[str]) -> list[Article]:
    if not config.articles.exists():
        raise SystemExit(f"article file not found: {config.articles} (run export-bundle locally first)")
    articles = load_articles(config.articles)
    missing = [i for i in ids if i not in articles]
    if missing:
        raise SystemExit(f"{len(missing)} requested articles are not in {config.articles}")
    return [articles[i] for i in ids]


# --------------------------------------------------------------------------------------------- run


def execute(
    config: BaselineConfig, root: Path, split: str, tasks: Sequence[str], inference_only: bool
) -> int:
    ids = split_ids(config, split)
    guard(config, split, ids)
    if not inference_only and not config.annotations.exists():
        raise SystemExit("reference annotations are absent here: pass --inference-only and finalize locally")
    from se363_baseline.backend import create_backend

    articles = load_subset(config, ids)
    out_dir = output_dir(config, split)
    fingerprint = config.inference_fingerprint()
    run_id = f"{config.run_name}-{split}-{fingerprint[:12]}"
    session_id = f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json_strict(out_dir / "model_config.json", model_config_record(config))
    sampler = GpuMemorySampler()
    with sampler:
        backend = create_backend(config)
        session: dict[str, Any] = {
            "session_id": session_id,
            "run_id": run_id,
            "split": split,
            "tasks": list(tasks),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "engine": config.runtime.backend,
            "engine_metadata": backend.metadata() if hasattr(backend, "metadata") else {},
            "model_load_seconds": round(float(getattr(backend, "load_seconds", 0.0)), 2),
            "batch_size": backend.batch_size,
            "hardware": hardware_report(),
            "dependencies": package_versions(),
        }
        wall: dict[str, float] = {}
        for task in tasks:  # A0 completes before B0 starts
            store = CheckpointStore(out_dir / f"{task}_raw_outputs.jsonl", fingerprint)
            before = len(store.records)
            start = time.perf_counter()
            run_task(config, backend, articles, task, store, run_id, session_id)
            wall[task] = round(time.perf_counter() - start, 3)
            session[f"{task}_checkpoint_records_at_start"] = before
            session[f"{task}_chunks_generated"] = len(store.records) - before
    session.update(
        finished=time.strftime("%Y-%m-%dT%H:%M:%S"),
        peak_rss_mb=peak_rss_mb(),
        gpu_memory=sampler.to_dict(),
        wall_seconds=wall,
    )
    with (out_dir / "sessions.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(session, ensure_ascii=False, sort_keys=True) + "\n")
    if inference_only or not all((out_dir / f"{t}_raw_outputs.jsonl").exists() for t in TASKS):
        LOG.info("inference finished (%s); run finalize once A0 and B0 raw outputs exist", ", ".join(tasks))
        return 0
    return finalize(config, root, split, rebuild=False, gpu_hourly_usd=None)


# ---------------------------------------------------------------------------------------- finalize


def _load_rows(path: Path, fingerprint: str, wanted: set[str]) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"missing raw outputs: {path}")
    rows = list(iter_jsonl(path))
    if any(r.get("inference_fingerprint") != fingerprint for r in rows):
        raise SystemExit(f"{path} was produced with another configuration")
    return [r for r in rows if r["article_id"] in wanted]


def finalize(
    config: BaselineConfig, root: Path, split: str, rebuild: bool, gpu_hourly_usd: float | None
) -> int:
    """Rebuild predictions from raw responses and evaluate. ``rebuild`` allows replacing prediction files
    produced by an earlier post-processing version (explicit flag, logged)."""
    ids = split_ids(config, split)
    guard(config, split, ids)
    out_dir = output_dir(config, split)
    if not config.annotations.exists():
        raise SystemExit(f"reference annotations not found: {config.annotations}")
    articles_all = load_articles(config.articles)
    articles = [articles_all[i] for i in ids]
    references = load_annotations(config.annotations)
    groups = {r["article_id"]: r["group_id"] for r in iter_jsonl(config.group_mapping)}
    fingerprint = config.inference_fingerprint()
    rows_by_task = {t: _load_rows(out_dir / f"{t}_raw_outputs.jsonl", fingerprint, set(ids)) for t in TASKS}
    preds = {t: build_predictions(articles, rows_by_task[t], t) for t in TASKS}
    for task in TASKS:
        path = out_dir / f"{task}_predictions.jsonl"
        if rebuild and path.exists():
            LOG.warning("replacing %s (--rebuild-predictions)", path)
        write_jsonl_strict(path, preds[task], force=rebuild)
    ev = config.evaluation
    header = {"evaluation_version": ev.version, "split": split, "protocol": "EVALUATION_PROTOCOL_vi.md"}
    a_metrics, a_rows, a_errors = evaluate_a0(
        {p["article_id"]: p for p in preds["a0"]}, references, articles_all, ids, ev, groups
    )
    b_metrics, b_rows, b_errors = evaluate_b0(
        {p["article_id"]: p for p in preds["b0"]}, references, articles_all, ids, ev, groups
    )
    write_json_strict(out_dir / "a0_metrics.json", {**header, **a_metrics}, force=True)
    write_json_strict(out_dir / "b0_metrics.json", {**header, **b_metrics}, force=True)
    write_jsonl_strict(out_dir / "a0_article_metrics.jsonl", a_rows, force=True)
    write_jsonl_strict(out_dir / "b0_article_metrics.jsonl", b_rows, force=True)
    write_jsonl_strict(out_dir / "a0_error_records.jsonl", a_errors, force=True)
    write_jsonl_strict(out_dir / "b0_error_records.jsonl", b_errors, force=True)
    failures = [
        {"task": task, "article_id": pred["article_id"], "article_status": pred["status"], **failure}
        for task in TASKS
        for pred in preds[task]
        for failure in pred["chunk_failures"]
    ]
    write_jsonl_strict(out_dir / "inference_failures.jsonl", failures, force=True)
    sessions = list(iter_jsonl(out_dir / "sessions.jsonl")) if (out_dir / "sessions.jsonl").exists() else []
    tasks_stats = {t: task_metrics(rows_by_task[t], len(ids)) for t in TASKS}
    runtime = {
        "split": split,
        "tasks": tasks_stats,
        "resources": resource_metrics(sessions),
        "cost": cost_metrics(tasks_stats, gpu_hourly_usd),
        "not_measured_is_null": True,
    }
    write_json_strict(out_dir / "runtime_metrics.json", runtime, force=True)
    write_json_strict(
        out_dir / "hardware_report.json",
        {
            "inference_sessions": [
                {
                    "session_id": s.get("session_id"),
                    "started": s.get("started"),
                    "engine": s.get("engine"),
                    "engine_metadata": s.get("engine_metadata"),
                    "hardware": s.get("hardware"),
                    "gpu_memory": s.get("gpu_memory"),
                }
                for s in sessions
            ],
            "finalize_host": hardware_report(),
            "note": "inference hardware is recorded per session at run time; finalize needs no model or GPU",
        },
        force=True,
    )
    split_file = config.splits_dir / f"{'train' if split == SMOKE else split}.jsonl"
    manifest = {
        "run_id": f"{config.run_name}-{split}-{fingerprint[:12]}",
        "split": split,
        "articles": len(ids),
        "article_ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
        "config_path": str(config.source_path.relative_to(root))
        if config.source_path.is_relative_to(root)
        else str(config.source_path),
        "config_sha256": sha256_file(config.source_path),
        "config": config.raw,
        "inference_fingerprint": fingerprint,
        "inputs": {
            "articles_file": str(config.articles.relative_to(root))
            if config.articles.is_relative_to(root)
            else str(config.articles),
            "articles_sha256": sha256_file(config.articles),
            "source_articles_sha256": sha256_file(config.source_articles)
            if config.source_articles and config.source_articles.exists()
            else None,
            "annotations_sha256": sha256_file(config.annotations),
            "split_manifest_sha256": sha256_file(config.split_manifest),
            "split_file_sha256": sha256_file(split_file),
            "group_mapping_sha256": sha256_file(config.group_mapping),
            "split_version": read_json(config.split_manifest)["split_version"],
        },
        "model": model_config_record(config),
        "dependencies_finalize_host": package_versions(),
        "dependencies_inference_sessions": [s.get("dependencies") for s in sessions],
        "seed": config.runtime.seed,
        "evaluation_version": ev.version,
        "gpu_hourly_usd": gpu_hourly_usd,
        "determinism": DETERMINISM,
        "test_split_policy": "locked; the runner rejects --split test and any Test article id",
        "reference_status": a_metrics["reference_status"],
        **git_state(root),
    }
    write_json_strict(out_dir / "run_manifest.json", manifest, force=True)
    LOG.info(
        "A0 strict micro F1 %.4f | B0 typed event micro F1 %.4f",
        a_metrics["strict_micro"]["f1"],
        b_metrics["typed_event_micro"]["f1"],
    )
    return 0


# --------------------------------------------------------------------------------------- preflight


def preflight(config: BaselineConfig, split: str) -> int:
    """Check the HF tokenizer and Qwen3 chat template (enable_thinking=False) against our rendering,
    count real prompt tokens, plan chunks and verify context budget and full-text coverage."""
    ids = split_ids(config, split)
    guard(config, split, ids)
    try:
        from transformers import AutoTokenizer
    except ImportError as exc:
        raise SystemExit("preflight needs the HF tokenizer: uv sync --locked --extra tokenizer") from exc
    tokenizer = AutoTokenizer.from_pretrained(str(config.model.path), local_files_only=True)

    def count(text: str) -> int:
        return len(tokenizer.encode(text, add_special_tokens=False))

    articles = load_subset(config, ids)
    report: dict[str, Any] = {
        "split": split,
        "articles": len(ids),
        "tokenizer_path": str(config.model.path),
        "n_ctx": config.runtime.n_ctx,
        "tasks": {},
    }
    template_checks = 0
    for task in TASKS:
        system = config.prompt_text(task)
        max_tokens = config.generation.max_tokens[task]
        stats = {
            "chunks": 0,
            "chunked_articles": 0,
            "max_prompt_tokens": 0,
            "max_prompt_plus_output": 0,
            "over_context": 0,
            "coverage_ok": 0,
            "content_tokens": [],
        }
        for article in articles:
            plan = plan_article(article, count, system, config, task)
            assert_full_coverage(article.clean_content, plan.chunks)
            stats["coverage_ok"] += 1
            stats["chunks"] += len(plan.chunks)
            stats["chunked_articles"] += int(len(plan.chunks) > 1)
            stats["content_tokens"].append(plan.content_tokens)
            for chunk in plan.chunks:
                user = user_message(article, chunk, len(plan.chunks))
                ours = render(system, user)
                # every rendered prompt is compared with the HF chat template
                reference = tokenizer.apply_chat_template(
                    [{"role": "system", "content": system.strip()}, {"role": "user", "content": user}],
                    tokenize=False,
                    add_generation_prompt=True,
                    enable_thinking=False,
                )
                if reference != ours:
                    raise SystemExit(
                        f"rendered prompt differs from the HF chat template ({article.article_id})"
                    )
                template_checks += 1
                n = count(ours)
                stats["max_prompt_tokens"] = max(stats["max_prompt_tokens"], n)
                stats["max_prompt_plus_output"] = max(stats["max_prompt_plus_output"], n + max_tokens)
                stats["over_context"] += int(n + max_tokens > config.runtime.n_ctx)
        tokens = sorted(stats.pop("content_tokens"))
        stats["content_tokens_max"] = tokens[-1] if tokens else 0
        stats["content_tokens_median"] = tokens[len(tokens) // 2] if tokens else 0
        report["tasks"][task] = stats
    report["chat_template_checks_identical"] = template_checks
    report["non_thinking_suffix"] = render("", "").endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
    report["ok"] = all(
        s["over_context"] == 0 and s["coverage_ok"] == len(ids) for s in report["tasks"].values()
    )
    out = output_dir(config, split) / f"context_preflight_{split}.json"
    write_json_strict(out, report, force=True)
    LOG.info("preflight %s: %s -> %s", split, "OK" if report["ok"] else "FAILED", out)
    return 0 if report["ok"] else 1


# ------------------------------------------------------------------------------------ GPU bundle


BUNDLE_CODE = ("experiments/nlp_core", "experiments/initial_baseline")
EXCLUDE_PARTS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}


def export_bundle(config: BaselineConfig, root: Path, out: Path) -> int:
    """Write the article subset (Train smoke + Dev only) and a tarball with code, configs, prompts and
    split id files. No annotations, no Test texts, no full Silver snapshot are included."""
    if config.source_articles is None or not config.source_articles.exists():
        raise SystemExit("data.source_articles (the Silver snapshot) is required to export the bundle")
    if out.exists():
        raise SystemExit(f"{out} exists; refusing to overwrite")
    ids = split_ids(config, SMOKE) + load_split_ids(config.splits_dir, "dev")
    assert_no_test_articles(ids, config.splits_dir)
    by_id: dict[str, dict[str, Any]] = {}
    for line in config.source_articles.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            by_id[record["article_id"]] = record
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise SystemExit(f"{len(missing)} split ids are not in the Silver snapshot")
    subset = [by_id[i] for i in sorted(set(ids))]
    text = "".join(dumps_line(r) + "\n" for r in subset)
    if config.articles.exists() and config.articles.read_text(encoding="utf-8") != text:
        raise SystemExit(f"{config.articles} exists with different content")
    config.articles.parent.mkdir(parents=True, exist_ok=True)
    config.articles.write_text(text, encoding="utf-8")
    manifest = {
        "articles": len(subset),
        "smoke_train_ids": split_ids(config, SMOKE),
        "dev_ids": len(load_split_ids(config.splits_dir, "dev")),
        "articles_sha256": sha256_file(config.articles),
        "source_articles_sha256": sha256_file(config.source_articles),
        "contains_annotations": False,
        "contains_test_texts": False,
    }
    write_json_strict(config.articles.with_suffix(".manifest.json"), manifest, force=True)
    data_files = [
        config.articles,
        config.articles.with_suffix(".manifest.json"),
        config.split_manifest,
        *(config.splits_dir / f"{s}.jsonl" for s in ("train", "dev", "test")),
    ]
    with tarfile.open(out, "w:gz") as tar:
        for top in BUNDLE_CODE:
            for path in sorted((root / top).rglob("*")):
                if (
                    path.is_file()
                    and not EXCLUDE_PARTS & set(path.relative_to(root).parts)
                    and not path.name.endswith(".egg-info")
                ):
                    tar.add(path, arcname=str(path.relative_to(root)))
        for path in data_files:
            tar.add(path, arcname=str(path.relative_to(root)))
    LOG.info("bundle %s (%d articles; sha256 %s)", out, len(subset), sha256_file(out))
    return 0


# ------------------------------------------------------------------------------ GPU host helpers


def verify_model(config: BaselineConfig) -> int:
    """Verify every pinned file of the model snapshot (vLLM) or the GGUF file (llama.cpp)."""
    from se363_baseline.backend import verify_snapshot

    if config.runtime.backend == "vllm":
        verified = verify_snapshot(config.model.path, config.model.files)
        LOG.info("model snapshot OK: %d files verified in %s", len(verified), config.model.path)
    else:
        if sha256_file(config.model.path) != config.model.sha256:
            raise SystemExit("GGUF SHA-256 differs from the pinned value")
        LOG.info("GGUF OK: %s", config.model.path)
    return 0


def inspect_outputs(config: BaselineConfig, split: str) -> int:
    """Annotation-free check of raw outputs on the GPU host: counts, JSON validity, schema compliance,
    truncation, input coverage, errors, OOM and per-session checkpoint reuse."""
    ids = split_ids(config, split)
    guard(config, split, ids)
    out_dir = output_dir(config, split)
    fingerprint = config.inference_fingerprint()
    summary: dict[str, Any] = {"split": split, "articles_expected": len(ids)}
    for task in TASKS:
        path = out_dir / f"{task}_raw_outputs.jsonl"
        if not path.exists():
            summary[task] = "not run"
            continue
        rows = _load_rows(path, fingerprint, set(ids))
        stats = task_metrics(rows, len(ids))
        summary[task] = {
            k: stats[k]
            for k in (
                "articles",
                "chunks",
                "chunked_articles",
                "inference_success_rate",
                "json_validity_rate",
                "schema_compliance_rate",
                "truncation_rate",
                "input_coverage_rate",
                "inference_errors",
                "oom_count",
                "generation_wall_seconds",
                "request_latency_s",
                "batch_latency_s",
            )
        }
    sessions = list(iter_jsonl(out_dir / "sessions.jsonl")) if (out_dir / "sessions.jsonl").exists() else []
    summary["sessions"] = [
        {
            "session_id": s.get("session_id"),
            "tasks": s.get("tasks"),
            **{
                k: v
                for k, v in s.items()
                if k.endswith(("_chunks_generated", "_checkpoint_records_at_start"))
            },
        }
        for s in sessions
    ]
    LOG.info("%s", json.dumps(summary, ensure_ascii=False, indent=1))
    complete = all(isinstance(summary[t], dict) and summary[t]["articles"] == len(ids) for t in TASKS)
    return 0 if complete else 2


# -------------------------------------------------------------------------------------- checksums


def checksums(directory: Path, verify: bool) -> int:
    target = directory / "SHA256SUMS"
    files = sorted(p for p in directory.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    lines = [f"{sha256_file(p)}  {p.relative_to(directory)}" for p in files]
    if verify:
        expected = target.read_text(encoding="utf-8").splitlines()
        bad = sorted(set(expected) ^ set(lines))
        for line in bad:
            LOG.error("mismatch: %s", line)
        LOG.info("%s: %s", target, "OK" if not bad else f"{len(bad)} differences")
        return 0 if not bad else 1
    if target.exists() and target.read_text(encoding="utf-8").splitlines() != lines:
        raise SystemExit(f"{target} exists with different content; verify first or remove it explicitly")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    LOG.info("wrote %s (%d files)", target, len(lines))
    return 0


# ------------------------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(
        prog="se363-baseline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command",
        choices=[
            "preflight",
            "smoke",
            "run",
            "finalize",
            "export-bundle",
            "checksums",
            "verify-model",
            "inspect",
        ],
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--split", default="dev", help="dev (default) or smoke; test is locked")
    parser.add_argument("--task", choices=["a0", "b0", "all"], default="all")
    parser.add_argument("--inference-only", action="store_true", help="skip evaluation (GPU host)")
    parser.add_argument(
        "--rebuild-predictions",
        action="store_true",
        help="finalize: replace prediction files built by an earlier post-processing version",
    )
    parser.add_argument(
        "--smoke", action="store_true", help="finalize/preflight: use the smoke Train articles"
    )
    parser.add_argument("--gpu-hourly-usd", type=float, help="finalize: actual GPU price for the cost metric")
    parser.add_argument("--out", type=Path, help="export-bundle: tarball path")
    parser.add_argument("--dir", type=Path, help="checksums: directory")
    parser.add_argument("--verify", action="store_true", help="checksums: verify instead of writing")
    args = parser.parse_args(argv)
    split = SMOKE if args.command == "smoke" or args.smoke else args.split
    if split != SMOKE:
        assert_split_allowed(split)  # before loading anything
    if args.command == "checksums":
        if args.dir is None:
            parser.error("checksums needs --dir")
        return checksums(args.dir.resolve(), args.verify)
    if args.config is None:
        parser.error("--config is required")
    root = repo_root()
    config = load_config(args.config.resolve(), root)
    tasks = list(TASKS) if args.task == "all" else [args.task]
    if args.command in ("smoke", "run"):
        return execute(config, root, split, tasks, args.inference_only)
    if args.command == "finalize":
        return finalize(config, root, split, args.rebuild_predictions, args.gpu_hourly_usd)
    if args.command == "preflight":
        return preflight(config, split)
    if args.command == "verify-model":
        return verify_model(config)
    if args.command == "inspect":
        return inspect_outputs(config, split)
    if args.out is None:
        parser.error("export-bundle needs --out")
    return export_bundle(config, root, args.out.resolve())


if __name__ == "__main__":
    sys.exit(main())
