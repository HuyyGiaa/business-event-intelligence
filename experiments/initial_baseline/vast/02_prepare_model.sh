#!/usr/bin/env bash
# Step 3: download the pinned model snapshot from Hugging Face and verify every file checksum.
source "$(dirname "$0")/common.sh"
(cd "$EXP_DIR" && uv run --locked --extra vllm python - "$MODEL_REPO" "$MODEL_REVISION" "$MODEL_DIR" <<'PY'
import sys, tomllib
from pathlib import Path
from huggingface_hub import snapshot_download
repo, revision, target = sys.argv[1:4]
files = list(tomllib.loads(Path("configs/baseline_v1_vllm.toml").read_text())["model"]["files"])
snapshot_download(repo_id=repo, revision=revision, local_dir=target, allow_patterns=files)
PY
)
baseline verify-model | tee "$LOG_DIR/verify_model.txt"
# Inputs sent with the bundle: check them against the manifest written locally.
(cd "$ROOT_DIR" && python3 - <<'PY'
import hashlib, json
from pathlib import Path
base = Path("data/phase3/initial_baseline/gpu_inputs")
manifest = json.loads((base / "articles_train5_dev115.manifest.json").read_text())
digest = hashlib.sha256((base / "articles_train5_dev115.jsonl").read_bytes()).hexdigest()
assert digest == manifest["articles_sha256"], "article subset differs from the local manifest"
print("article subset OK:", manifest["articles"], "articles")
PY
)
