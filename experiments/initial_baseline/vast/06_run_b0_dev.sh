#!/usr/bin/env bash
# Step 7: B0 on the full Dev split (resumable), then an annotation-free summary of both tasks.
source "$(dirname "$0")/common.sh"
baseline run --split dev --task b0 --inference-only 2>&1 | tee -a "$LOG_DIR/dev_b0.txt"
baseline inspect --split dev 2>&1 | tee "$LOG_DIR/inspect_dev.txt"
