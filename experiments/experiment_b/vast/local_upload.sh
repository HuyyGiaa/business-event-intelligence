#!/usr/bin/env bash
# Local: send the Experiment B instance bundle (code + Train/Dev bundle, no Test text) to one instance and unpack it.
# Only after the owner confirmed processing on external infrastructure. Usage: local_upload.sh HOST PORT BUNDLE.tar.gz
set -euo pipefail
host="$1"; port="$2"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }; bundle="$3"
(cd "$(dirname "$bundle")" && sha256sum -c "$(basename "$bundle").sha256")
# Vast images have no sftp-server (scp fails): stream through ssh.
run_ssh "mkdir -p /workspace/bei && cat > /workspace/expb_gpu_bundle.tar.gz" < "$bundle"
remote=$(run_ssh "sha256sum /workspace/expb_gpu_bundle.tar.gz | cut -d' ' -f1")
[ "$remote" = "$(cut -d' ' -f1 "$bundle.sha256")" ] || { echo "FAIL: upload checksum differs"; exit 1; }
run_ssh "tar -xzf /workspace/expb_gpu_bundle.tar.gz -C /workspace/bei && echo unpacked"
