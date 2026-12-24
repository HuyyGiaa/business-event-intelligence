#!/usr/bin/env bash
# Step 5: check smoke outputs (validity, truncation, coverage) and that a rerun reuses the checkpoint.
source "$(dirname "$0")/common.sh"
baseline inspect --smoke 2>&1 | tee "$LOG_DIR/inspect_smoke.txt"
echo "--- resume check: rerunning the smoke test must generate 0 new chunks"
baseline smoke --inference-only 2>&1 | grep -E "reused from checkpoint|to generate" | tee "$LOG_DIR/resume_smoke.txt"
if [ "$(grep -c ' 0 to generate' "$LOG_DIR/resume_smoke.txt")" = 2 ] \
   && ! grep -Eq ' [1-9][0-9]* to generate' "$LOG_DIR/resume_smoke.txt"; then
  echo "RESUME OK"
else
  echo "RESUME CHECK FAILED"; exit 1
fi
echo "Send inspect_smoke.txt to the owner and wait for approval before the Dev runs."
