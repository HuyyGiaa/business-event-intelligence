#!/usr/bin/env bash
# Local, Final Test only (after freeze): send the text-only Test bundle and the Test assets (B03 retrieval: Test
# ids -> Train demo ids) to the instance. Refuses anything that looks like reference labels.
# Usage: local_upload_test.sh HOST PORT
set -euo pipefail
host="$1"; port="$2"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
bundle="$root/data/phase3/experiment_b/gpu_bundle/test_v1"
assets="$root/data/phase3/experiment_b/test_assets"
if grep -lE '"(events|entities)"|"annotations": *[^n ]' "$bundle"/* "$assets"/* >/dev/null 2>&1; then
  echo "FAIL: a Test file contains label fields"; exit 1
fi
tarball="$(mktemp -d)/test_inputs.tar.gz"
tar -C "$(dirname "$bundle")" -czf "$tarball" "$(basename "$bundle")" -C "$(dirname "$assets")" "$(basename "$assets")"
want=$(sha256sum "$tarball" | cut -d' ' -f1)
run_ssh "cat > /workspace/test_inputs.tar.gz" < "$tarball"
got=$(run_ssh "sha256sum /workspace/test_inputs.tar.gz | cut -d' ' -f1")
[ "$got" = "$want" ] || { echo "FAIL: upload checksum differs"; exit 1; }
run_ssh "cd /workspace && rm -rf test_bundle test_assets test_v1 && tar -xzf test_inputs.tar.gz && mv test_v1 test_bundle && echo unpacked"
rm -f "$tarball"
echo "sha256 $want"
