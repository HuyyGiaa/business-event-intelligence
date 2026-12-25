#!/usr/bin/env bash
# Step 4: GPU smoke test on the 5 Train articles (A0 then B0), preceded by the context preflight.
source "$(dirname "$0")/common.sh"
(cd "$EXP_DIR" && uv run --locked --extra vllm se363-baseline preflight --split smoke --config "$CONFIG") \
  2>&1 | tee "$LOG_DIR/preflight_smoke.txt"
baseline smoke --inference-only 2>&1 | tee "$LOG_DIR/smoke.txt"
