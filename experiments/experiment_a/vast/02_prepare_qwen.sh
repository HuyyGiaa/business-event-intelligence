#!/usr/bin/env bash
# Step 2 (A07, A08 only): download Qwen3-4B at the pinned revision into data/models and verify every pinned file
# (sha256 for LFS files, git blob sha1 for small files, as in the Initial Baseline config).
source "$(dirname "$0")/common.sh"
cd "$EXP_DIR" && uv run --locked --extra cu126 python - "$ROOT_DIR" "$QWEN_REVISION" <<'PY' | tee "$LOG_DIR/verify_qwen.txt"
import hashlib, sys, tomllib
from pathlib import Path
from huggingface_hub import snapshot_download
root, revision = Path(sys.argv[1]), sys.argv[2]
cfg = tomllib.loads((root / "experiments/initial_baseline/configs/baseline_v1_vllm.toml").read_text())["model"]
assert cfg["revision"] == revision
target = root / cfg["path"]
snapshot_download(cfg["repo"], revision=revision, local_dir=target, allow_patterns=list(cfg["files"]))
for name, pin in cfg["files"].items():
    data = (target / name).read_bytes()
    algo, want = pin.split(":")
    got = hashlib.sha256(data).hexdigest() if algo == "sha256" else hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    assert got == want, f"{name}: {algo} mismatch"
print("Qwen3-4B snapshot OK:", len(cfg["files"]), "files verified at", revision)
PY
