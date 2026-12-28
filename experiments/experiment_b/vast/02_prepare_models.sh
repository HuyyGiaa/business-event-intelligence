#!/usr/bin/env bash
# Step 2: download the pinned model snapshots and verify every pinned file (sha256 for LFS files, git blob
# sha1 for small files). Usage: 02_prepare_models.sh qwen|vit5 [...]
source "$(dirname "$0")/common.sh"
cd "$EXP_DIR" && uv run --locked --extra "${SE363_EXTRA:-cu126}" python - "$ROOT_DIR" "$@" <<'PY' | tee -a "$LOG_DIR/verify_models.txt"
import hashlib, sys, time, tomllib
from pathlib import Path
from huggingface_hub import snapshot_download
root, wanted = Path(sys.argv[1]), sys.argv[2:]
sources = {
    "qwen": tomllib.loads((root / "experiments/initial_baseline/configs/baseline_v1_vllm.toml").read_text())["model"],
    "vit5": tomllib.loads((root / "experiments/experiment_b/configs/b05_vit5_sft.toml").read_text())["model"],
}
for name in wanted:
    cfg = sources[name]
    target = root / cfg["path"]
    t0 = time.time()
    snapshot_download(cfg["repo"], revision=cfg["revision"], local_dir=target, allow_patterns=list(cfg["files"]))
    for fname, pin in cfg["files"].items():
        data = (target / fname).read_bytes()
        algo, want = pin.split(":")
        got = hashlib.sha256(data).hexdigest() if algo == "sha256" else hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        assert got == want, f"{name} {fname}: {algo} mismatch"
    print(f"{name} snapshot OK: {len(cfg['files'])} files verified at {cfg['revision']} in {time.time() - t0:.0f}s")
PY
