#!/usr/bin/env bash
# Step 6: A0 on the full Dev split (resumable: rerun the same command after an interruption).
source "$(dirname "$0")/common.sh"
(cd "$EXP_DIR" && uv run --locked --extra vllm se363-baseline preflight --split dev --config "$CONFIG") \
  2>&1 | tee "$LOG_DIR/preflight_dev.txt"
baseline run --split dev --task a0 --inference-only 2>&1 | tee -a "$LOG_DIR/dev_a0.txt"
