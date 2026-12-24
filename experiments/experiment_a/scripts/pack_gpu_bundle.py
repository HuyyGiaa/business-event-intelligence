"""Pack everything one Vast.ai instance needs for Experiment A into a single tar.gz (+ .sha256).

Contents (paths relative to the repository root, recreated on the instance):
* code: experiments/{nlp_core, initial_baseline, experiment_a} (no venvs, caches, docs zips) and the
  notebooks in experiments/notebooks/experiment_a;
* data/phase3/splits/v1: split manifest and id lists only (the Test id list is what the guard refuses);
* data/phase3/initial_baseline/dev_vllm_bf16/a0_raw_outputs.jsonl: A00 chunk plan reference for A07;
* data/phase3/experiment_a/gpu_bundle/train_dev_v1: Train/Dev texts and annotations (test_articles = 0).

Nothing else of data/ is shipped (no Silver snapshot, no full annotation file, no Test text). Ship only
after the owner confirmed processing on external infrastructure.

    uv run --extra cpu python scripts/pack_gpu_bundle.py --out <file.tar.gz>
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

SKIP_DIRS = {".venv", ".venv-vllm", "__pycache__", ".pytest_cache", ".ruff_cache", ".ipynb_checkpoints", "outputs"}
CODE = [
    "experiments/nlp_core",
    "experiments/initial_baseline",
    "experiments/experiment_a",
    "experiments/notebooks/experiment_a",
]
DATA = [
    "data/phase3/splits/v1",
    "data/phase3/initial_baseline/dev_vllm_bf16/a0_raw_outputs.jsonl",
    "data/phase3/experiment_a/gpu_bundle/train_dev_v1",
]
SECRET = re.compile(rb"\bhf_[A-Za-z0-9]{30,}\b")


def files_under(root: Path, rel: str) -> list[Path]:
    p = root / rel
    if p.is_file():
        return [p]
    return sorted(
        f
        for f in p.rglob("*")
        if f.is_file() and not (set(f.relative_to(root).parts) & SKIP_DIRS) and not f.name.endswith((".zip", ".tar.gz"))
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    from se363_experiment_a.data import load_bundle, repo_root

    root = repo_root()
    bundle = load_bundle(root / DATA[2])  # verifies hashes and the zero-Test certificate
    assert not set(bundle.articles) - set(bundle.train_ids) - set(bundle.dev_ids), "bundle has non Train/Dev text"
    out = Path(args.out).resolve()
    if out.exists():
        sys.exit(f"{out} exists")
    files = [f for rel in CODE + DATA for f in files_under(root, rel)]
    leaks = [str(f.relative_to(root)) for f in files if f.stat().st_size < 50_000_000 and SECRET.search(f.read_bytes())]
    if leaks:
        sys.exit(f"credential-like strings found, not packing: {leaks}")
    listing = {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for f in files:
            tar.add(f, arcname=str(f.relative_to(root)))
        data = json.dumps(
            {
                "files": listing,
                "train_articles": len(bundle.train_ids),
                "dev_articles": len(bundle.dev_ids),
                "test_articles": 0,
            },
            indent=2,
            sort_keys=True,
        ).encode()
        info = tarfile.TarInfo("GPU_BUNDLE_MANIFEST.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    print(json.dumps({"out": str(out), "files": len(files), "bytes": out.stat().st_size, "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
