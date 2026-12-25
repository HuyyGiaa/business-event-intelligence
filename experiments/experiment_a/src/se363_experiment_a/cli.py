"""``se363-exp-a``: data bundle, segmentation cache, alignment check, GPU environment preflight, notebook
execution with automatic export and packaging, run verification, model artifact export and reload check.

Only the ``freeze`` / ``segment-test`` / ``test-bundle`` / ``test-predict`` / ``test-score`` commands reach the
Test split, and only through :mod:`se363_experiment_a.final_test` once a frozen evaluation manifest exists;
every other command refuses Test."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from se363_experiment_a.data import load_repo, repo_root, write_bundle

NOTEBOOK_DIR = "experiments/notebooks/experiment_a"


def cmd_segment(args: argparse.Namespace) -> int:
    from se363_experiment_a.adapters.word_tagging import VnCoreNLPSegmenter
    from se363_experiment_a.pipeline import VNCORENLP_COMMIT, segmentation_cache_path

    root = repo_root()
    ds = load_repo(root)
    seg = VnCoreNLPSegmenter(
        root / f"data/models/vncorenlp/{VNCORENLP_COMMIT}/VnCoreNLP-1.2.jar", segmentation_cache_path(root)
    )
    items = [(a, f, ds.articles[a].text(f)) for a in ds.train_ids + ds.dev_ids for f in ("title", "clean_content")]
    seg.segment(items)
    print(json.dumps(seg.report(), indent=2))
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    from se363_experiment_a.pipeline import segmentation_cache_path

    root = repo_root()
    ds = load_repo(root)
    extra = {}
    cache = segmentation_cache_path(root)
    if cache.exists():
        extra["segmentation/vncorenlp_train_dev.jsonl"] = cache
    manifest = write_bundle(ds, Path(args.out), extra)
    print(json.dumps({k: v for k, v in manifest.items() if k != "source_sha256"}, indent=2))
    return 0


def cmd_alignment(args: argparse.Namespace) -> int:
    from se363_experiment_a.alignment_check import run_alignment_check

    report = run_alignment_check(repo_root(), Path(args.out) if args.out else None)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


def cmd_preflight(args: argparse.Namespace) -> int:
    """Environment check on a GPU instance before any run: CUDA, BF16, VRAM, disk, data, model cache."""
    import torch

    root = repo_root()
    checks: dict[str, object] = {
        "cuda_available": torch.cuda.is_available(),
        "torch": torch.__version__,
        "cuda_build": torch.version.cuda,
    }
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        checks.update(
            gpu=p.name,
            vram_gib=round(p.total_memory / 2**30, 1),
            bf16=torch.cuda.is_bf16_supported(),
            gpus=torch.cuda.device_count(),
        )
    checks["disk_free_gib"] = round(shutil.disk_usage(root).free / 2**30, 1)
    checks["hf_home"] = os.environ.get("HF_HOME", str(Path.home() / ".cache/huggingface"))
    checks["data_bundle"] = os.environ.get("SE363_DATA_BUNDLE")
    try:
        from se363_experiment_a.data import load_dataset

        ds = load_dataset()
        checks["dataset"] = {"source": ds.source, "train": len(ds.train_ids), "dev": len(ds.dev_ids)}
    except Exception as exc:  # report, then fail
        checks["dataset_error"] = f"{type(exc).__name__}: {exc}"
    ok = (
        bool(checks["cuda_available"])
        and checks.get("bf16") is True
        and "dataset_error" not in checks
        and float(checks["disk_free_gib"]) >= args.min_disk_gib
    )
    if args.require_phobert:
        from se363_experiment_a.hf_access import check_phobert

        checks["phobert_access"] = check_phobert()
        ok = ok and bool(checks["phobert_access"]["passed"])
    checks["passed"] = ok
    print(json.dumps(checks, indent=2))
    return 0 if ok else 1


def latest_run_dir(root: Path, notebook: str, since: float) -> Path | None:
    from se363_experiment_a.runs import outputs_root

    prefix = notebook.split("_", 1)[0]
    candidates = [p for p in outputs_root(root).glob(f"{prefix}_*/run_*") if p.stat().st_mtime >= since - 1]
    return max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None


def cmd_run_notebook(args: argparse.Namespace) -> int:
    """Execute one notebook top to bottom in a fresh kernel, copy the executed notebook into its run
    directory, refresh SHA256SUMS and package the run (checkpoints only with --with-checkpoints)."""
    import time

    from se363_experiment_a.runs import Run

    root = repo_root()
    nb = root / NOTEBOOK_DIR / f"{args.notebook}.ipynb"
    if not nb.exists():
        raise SystemExit(f"no notebook {nb}")
    env = dict(os.environ, SE363_PROFILE=args.profile, SE363_RUNNER="1")
    if args.resume:
        env["SE363_RESUME_RUN_ID"] = args.resume
    env.pop("SE363_SEED", None)
    if args.seed is not None:
        env["SE363_SEED"] = str(args.seed)  # replaces training.seed only; recorded in config _meta
    out_dir = root / "experiments/outputs/experiment_a/_executed"
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    stamp = time.strftime("%Y%m%dT%H%M%S")
    executed = out_dir / f"{args.notebook}__{args.profile}__{stamp}.ipynb"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "jupyter",
            "nbconvert",
            "--to",
            "notebook",
            "--execute",
            f"--ExecutePreprocessor.timeout={args.timeout}",
            "--ExecutePreprocessor.kernel_name=python3",
            "--output",
            str(executed),
            str(nb),
        ],
        cwd=nb.parent,
        env=env,
        check=False,
    )
    prefix = args.notebook.split("_", 1)[0]
    if args.resume:
        from se363_experiment_a.runs import outputs_root

        found = list(outputs_root(root).glob(f"{prefix}_*/run_{args.resume}"))
        run_dir = found[0] if found else None
    else:
        run_dir = latest_run_dir(root, args.notebook, started)
    if run_dir is None:
        print("no run directory was created", file=sys.stderr)
        return proc.returncode or 1
    if executed.exists():
        shutil.copy2(executed, run_dir / "executed_notebook.ipynb")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    run = Run(run_dir, manifest)
    if proc.returncode != 0 and manifest["status"] == "running":
        run.close("failed", error=f"notebook execution failed (exit {proc.returncode})")
    else:
        run.checksums()
    pkg = run.package(include_checkpoints=args.with_checkpoints)
    print(json.dumps({"run_dir": str(run_dir), "status": run.manifest["status"], "package": str(pkg)}, indent=2))
    return proc.returncode


def cmd_verify(args: argparse.Namespace) -> int:
    from se363_experiment_a.runs import verify_checksums

    bad = verify_checksums(Path(args.run_dir))
    print("OK" if not bad else f"changed: {bad}")
    return 0 if not bad else 1


def cmd_export_artifact(args: argparse.Namespace) -> int:
    from se363_experiment_a.artifacts import export

    out = export(Path(args.run_dir), out_dir=Path(args.out) if args.out else None)
    print(json.dumps({"artifact": str(out)}, indent=2))
    return 0


def cmd_verify_artifact(args: argparse.Namespace) -> int:
    from se363_experiment_a.artifacts import verify

    report = verify(
        Path(args.artifact_dir),
        args.device,
        Path(args.run_dir) if args.run_dir else None,
        args.tolerance_f1,
        Path(args.scratch) if args.scratch else None,
        args.keep_merged,
    )
    brief = {k: report.get(k) for k in ("passed", "device", "abs_delta_strict_micro_f1", "report_path")}
    brief["checksums"] = report["checksums"]["passed"]
    cmp = report.get("comparison")
    if isinstance(cmp, dict):
        brief["comparison"] = {k: v for k, v in cmp.items() if k != "differing_article_ids"}
    if isinstance(report.get("reload"), dict) and "files" in report["reload"]:
        brief["merged_files_match"] = report["reload"]["exact_match"]
    print(json.dumps(brief, indent=2))
    return 0 if report["passed"] else 1


def cmd_freeze(args: argparse.Namespace) -> int:
    from se363_experiment_a import final_test

    official = json.loads(Path(args.official).read_text(encoding="utf-8"))
    print(json.dumps({"frozen": str(final_test.freeze(repo_root(), official, Path(args.selection)))}, indent=2))
    return 0


def cmd_segment_test(args: argparse.Namespace) -> int:
    from se363_experiment_a import final_test

    root = repo_root()
    print(json.dumps(final_test.segment_test(root, final_test.load_frozen(root)), indent=2))
    return 0


def cmd_test_bundle(args: argparse.Namespace) -> int:
    from se363_experiment_a import final_test

    root = repo_root()
    manifest = final_test.write_test_bundle(root, final_test.load_frozen(root, args.frozen), Path(args.out))
    print(json.dumps(manifest, indent=2))
    return 0


def cmd_test_predict(args: argparse.Namespace) -> int:
    from se363_experiment_a import final_test

    info = final_test.predict(
        repo_root(), args.experiment, args.device, args.frozen, Path(args.merged_model) if args.merged_model else None
    )
    print(json.dumps(info, indent=2, default=str))
    return 0


def cmd_test_score(args: argparse.Namespace) -> int:
    from se363_experiment_a import final_test

    print(json.dumps(final_test.score(repo_root(), args.experiment, args.frozen), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-exp-a")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("segment", help="VnCoreNLP segmentation cache for Train+Dev (needs Java)").set_defaults(
        fn=cmd_segment
    )
    p = sub.add_parser("bundle", help="Train/Dev-only data bundle for a GPU instance")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_bundle)
    p = sub.add_parser("alignment-check", help="round-trip every adapter on Train and Dev")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_alignment)
    p = sub.add_parser("preflight", help="GPU instance environment check")
    p.add_argument("--min-disk-gib", type=float, default=30.0)
    p.add_argument("--require-phobert", action="store_true", help="also check gated PhoBERT access (A02/A03)")
    p.set_defaults(fn=cmd_preflight)
    p = sub.add_parser("run-notebook", help="execute a notebook and package its run")
    p.add_argument("notebook", help="e.g. A02_phobert_softmax")
    p.add_argument("--profile", required=True, choices=["smoke", "gpu_smoke", "full"])
    p.add_argument("--resume", help="run id to resume after an interruption")
    p.add_argument("--timeout", type=int, default=-1)
    p.add_argument("--with-checkpoints", action="store_true")
    p.add_argument("--seed", type=int, help="replace training.seed (trained models only); recorded in the run")
    p.set_defaults(fn=cmd_run_notebook)
    p = sub.add_parser("export-artifact", help="reusable model artifact of a finished training run")
    p.add_argument("run_dir")
    p.add_argument("--out", help="artifact directory (default: experiments/model_artifacts/experiment_a/...)")
    p.set_defaults(fn=cmd_export_artifact)
    p = sub.add_parser("verify-artifact", help="checksums + strict reload + Dev predictions vs the run")
    p.add_argument("artifact_dir")
    p.add_argument("--device", default="cpu")
    p.add_argument("--run-dir", help="run whose Dev predictions are compared (default: found by run id)")
    p.add_argument("--tolerance-f1", type=float, default=0.0, help="0 = identical predictions required")
    p.add_argument("--scratch", help="A08: where the re-merged weights are written (deleted afterwards)")
    p.add_argument("--keep-merged", action="store_true", help="A08: keep the re-merged model (Test generation)")
    p.set_defaults(fn=cmd_verify_artifact)

    p = sub.add_parser("freeze", help="write the frozen evaluation manifest (once, after Dev model selection)")
    p.add_argument("--official", required=True, help="JSON: ID -> {run_dir, artifact_dir}")
    p.add_argument("--selection", required=True, help="model selection report (JSON, decided on Dev)")
    p.set_defaults(fn=cmd_freeze)
    p = sub.add_parser("segment-test", help="VnCoreNLP cache of the Test text (frozen manifest required)")
    p.set_defaults(fn=cmd_segment_test)
    p = sub.add_parser("test-bundle", help="text-only Test bundle for GPU generation (frozen manifest required)")
    p.add_argument("--out", required=True)
    p.add_argument("--frozen")
    p.set_defaults(fn=cmd_test_bundle)
    p = sub.add_parser("test-predict", help="Test predictions of one frozen model (no labels loaded)")
    p.add_argument("experiment", choices=["A00", "A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08"])
    p.add_argument("--device", default="cpu")
    p.add_argument("--frozen")
    p.add_argument("--merged-model", help="A08: re-merged, digest-verified model directory")
    p.set_defaults(fn=cmd_test_predict)
    p = sub.add_parser("test-score", help="eval-v3 on Test of stored predictions (local)")
    p.add_argument("experiment", choices=["A00", "A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08"])
    p.add_argument("--frozen")
    p.set_defaults(fn=cmd_test_score)

    p = sub.add_parser("verify-run")
    p.add_argument("run_dir")
    p.set_defaults(fn=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
