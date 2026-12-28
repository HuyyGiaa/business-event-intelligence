"""Pack everything one Vast.ai instance needs for Experiment B into a single tar.gz (+ .sha256).

Contents (paths relative to the repository root, recreated on the instance):
* code: experiments/{nlp_core, initial_baseline, experiment_a, dataset_split, experiment_b} (no venvs, caches,
  outputs, docs zips);
* data/phase3/experiment_b/gpu_bundle/train_dev_v1: Train/Dev texts and annotations (test_articles = 0) with the
  Experiment B assets (inner split, demos, A06 Dev candidates, ViT5 added characters).

Of the split files only split_manifest.json (digests), train.jsonl and dev.jsonl: no file listing Test ids
(the local Test id list is only read to scan every packed file: the bundle holds 0 Test ids),
no Silver snapshot, no full annotation file, no Test text, no credential. Ship only after the owner approved
the GPU campaign.

    uv run --locked --extra cpu python scripts/pack_gpu_bundle.py --out <file.tar.gz>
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

SKIP_DIRS = {
    ".venv",
    ".venv-vllm",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".ipynb_checkpoints",
    "outputs",
    "design_audit",
}
CODE = [
    "experiments/nlp_core",
    "experiments/initial_baseline",
    "experiments/experiment_a",
    "experiments/dataset_split",
    "experiments/experiment_b",
]
SPLITS = (
    "data/phase3/splits/v1"  # read locally for the Test id scan only; never packed (owner: 0 Test ids in the bundle)
)
DATA = [
    "data/phase3/experiment_b/gpu_bundle/train_dev_v1",
    f"{SPLITS}/split_manifest.json",  # digests only (the B0 config checks it exists)
    f"{SPLITS}/train.jsonl",
    f"{SPLITS}/dev.jsonl",
]
SECRET = re.compile(rb"\bhf_[A-Za-z0-9]{30,}\b")


def files_under(root: Path, rel: str) -> list[Path]:
    p = root / rel
    if p.is_file():
        return [p]
    return sorted(
        f
        for f in p.rglob("*")
        if f.is_file()
        and not (set(f.relative_to(root).parts) & SKIP_DIRS)
        and not f.name.endswith((".zip", ".tar.gz", ".tar"))
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--include",
        action="append",
        default=[],
        help="extra repository path (file or directory) needed by a run, e.g. the B06 refit adapter and its Dev "
        "predictions for the post-hoc B08/B09 runs; scanned like every other file",
    )
    args = ap.parse_args()
    from se363_experiment_a.data import load_bundle, repo_root

    root = repo_root()
    bundle = load_bundle(root / DATA[0])  # verifies digests and the zero-Test certificate
    assert set(bundle.articles) == set(bundle.train_ids) | set(bundle.dev_ids), "bundle has non Train/Dev text"
    test_ids = {json.loads(x)["article_id"] for x in (root / SPLITS / "test.jsonl").read_text().splitlines() if x}
    out = Path(args.out).resolve()
    if out.exists():
        sys.exit(f"{out} exists")
    for rel in args.include:
        if not (root / rel).exists() or "test" in Path(rel).name.lower():
            sys.exit(f"--include {rel}: missing or a Test file")
    files = [f for rel in CODE + DATA for f in files_under(root, rel)]
    files += [
        f
        for rel in args.include
        for f in ([root / rel] if (root / rel).is_file() else sorted(x for x in (root / rel).rglob("*") if x.is_file()))
    ]
    leaks = [str(f.relative_to(root)) for f in files if f.stat().st_size < 50_000_000 and SECRET.search(f.read_bytes())]
    if leaks:
        sys.exit(f"credential-like strings found, not packing: {leaks}")
    for f in files:  # no Test article id in any packed file
        if f.stat().st_size < 50_000_000:
            text = f.read_text(encoding="utf-8", errors="ignore")
            if any(t in text for t in test_ids):
                sys.exit(f"a Test article id appears in {f.relative_to(root)}: not packing")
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
