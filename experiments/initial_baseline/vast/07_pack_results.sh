#!/usr/bin/env bash
# Step 8 (GPU side): pack raw outputs, sessions, configs and logs with SHA256SUMS for download.
source "$(dirname "$0")/common.sh"
stamp=$(date +%Y%m%dT%H%M%S)
pack="$ROOT_DIR/data/phase3/initial_baseline/vast_results_$stamp"
mkdir -p "$pack"
for d in smoke_train5_vllm_bf16 dev_vllm_bf16 vast_logs; do
  [ -d "$ROOT_DIR/data/phase3/initial_baseline/$d" ] && cp -r "$ROOT_DIR/data/phase3/initial_baseline/$d" "$pack/"
done
cp "$EXP_DIR/$CONFIG" "$EXP_DIR/uv.lock" "$pack/"
(cd "$EXP_DIR" && uv run --locked --extra vllm se363-baseline checksums --dir "$pack")
tar -C "$(dirname "$pack")" -czf "$pack.tar.gz" "$(basename "$pack")"
sha256sum "$pack.tar.gz" | tee "$pack.tar.gz.sha256"
echo "Download: $pack.tar.gz and $pack.tar.gz.sha256"
