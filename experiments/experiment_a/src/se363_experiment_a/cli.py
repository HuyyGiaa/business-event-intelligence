"""``se363-exp-a``: data bundle, segmentation cache, alignment check, GPU environment preflight, notebook
execution with automatic export and packaging, run verification. No command touches the Test split."""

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
    p.set_defaults(fn=cmd_run_notebook)
    p = sub.add_parser("verify-run")
    p.add_argument("run_dir")
    p.set_defaults(fn=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
