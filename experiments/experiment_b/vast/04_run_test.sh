#!/usr/bin/env bash
# Step 4 (Final Test, only after freeze): Test predictions of the frozen systems, in the vLLM environment.
# Needs the frozen manifest (outputs/experiment_b/_final), the text-only Test bundle and the Test assets, uploaded
# separately (/workspace/test_bundle, /workspace/test_assets). No reference label is on the instance.
# Packages outputs/experiment_b/_final/test as one tar.gz (+ .sha256) for local_fetch_test.sh.
# Usage: 04_run_test.sh B00 B03 B06
source "$(dirname "$0")/common.sh"
export SE363_TEST_BUNDLE=/workspace/test_bundle SE363_TEST_ASSETS=/workspace/test_assets
log="$LOG_DIR/test.log"
rm -f "$QUEUE_DIR/test.done"
finish() { code=$?; { echo "exit=$code"; echo "ended=$(date -u +%FT%TZ)"; } > "$QUEUE_DIR/test.done"; }
trap finish EXIT
{
  for id in "$@"; do
    echo "== $(date -u +%FT%TZ) test-predict $id"
    expb_vllm test-predict "$id"
  done
  pkg="$OUT_DIR/_final/_packages/test_predictions.tar.gz"
  mkdir -p "$(dirname "$pkg")"
  tar -C "$OUT_DIR/_final" -czf "$pkg" test
  sha256sum "$pkg" | sed "s#  .*/#  #" > "$pkg.sha256"
  echo "== $(date -u +%FT%TZ) packaged $(cat "$pkg.sha256")"
} 2>&1 | tee -a "$log"
exit "${PIPESTATUS[0]}"
