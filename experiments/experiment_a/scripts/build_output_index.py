"""Write the manifests that expose historical artifacts in the centralized output tree without copying them:
experiments/outputs/eda_error_analysis/HISTORICAL_ARTIFACTS.json (Phase 3.16 and 3.19 EDA outputs) and
experiments/outputs/experiment_a/HISTORICAL_ARTIFACTS.json (Initial Baseline Dev run, used by A00).
Canonical files stay under data/phase3; only paths, sizes and SHA-256 are recorded here.

Usage: uv run --extra cpu python scripts/build_output_index.py \
    --notebook-moves ../notebooks/eda_error_analysis/NOTEBOOK_MOVES.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from se363_nlp_core.io import sha256_file

from se363_experiment_a.data import repo_root


def index(root: Path, base: str) -> list[dict]:
    return [
        {"path": str(p.relative_to(root)), "bytes": p.stat().st_size, "sha256": sha256_file(p)}
        for p in sorted((root / base).rglob("*"))
        if p.is_file()
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--notebook-moves", required=True, help="JSON list of {old, new, sha256_before}")
    args = parser.parse_args()
    root = repo_root()
    moves = json.loads(Path(args.notebook_moves).read_text(encoding="utf-8"))
    for m in moves:
        m["sha256_after"] = sha256_file(root / m["new"])
        m["content_changed"] = m["sha256_after"] != m["sha256_before"]
    eda = {
        "purpose": "Index of the canonical EDA / error-analysis artifacts. Files are not copied.",
        "canonical_roots": ["data/phase3/eda", "data/phase3/eda/advanced"],
        "notebook_moves": moves,
        "note": "Moved notebooks were not re-executed; executed copies under data/phase3/eda keep the old paths "
        "in their recorded commands. Notebooks 02-04 differ only in the root-relative path of their "
        "reviews/ CSV inputs.",
        "files": index(root, "data/phase3/eda"),
    }
    out = root / "experiments/outputs/eda_error_analysis/HISTORICAL_ARTIFACTS.json"
    out.write_text(json.dumps(eda, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    base = {
        "purpose": "Initial Baseline (Phase 3.18) Dev artifacts imported by A00 without copying or new inference.",
        "canonical_root": "data/phase3/initial_baseline/dev_vllm_bf16",
        "files": index(root, "data/phase3/initial_baseline/dev_vllm_bf16"),
    }
    out2 = root / "experiments/outputs/experiment_a/HISTORICAL_ARTIFACTS.json"
    out2.parent.mkdir(parents=True, exist_ok=True)
    out2.write_text(json.dumps(base, indent=2) + "\n", encoding="utf-8")
    print(out, len(eda["files"]), out2, len(base["files"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
