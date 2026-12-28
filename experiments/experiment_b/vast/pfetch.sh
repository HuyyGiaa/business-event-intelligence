#!/usr/bin/env bash
# Local: download one remote file over N parallel ssh streams (byte ranges read with dd on the instance) and
# check it against the sha256 computed on the instance. Single ssh streams from Vast hosts run at ~1 MB/s
# (Experiment B campaign, 2026-12-27); B05-R has ~9 GB of checkpoints and artifacts to bring back.
# Usage: pfetch.sh HOST PORT REMOTE_PATH LOCAL_PATH [STREAMS] [EXPECTED_SHA256]
set -euo pipefail
host="$1"; port="$2"; src="$3"; dst="$4"; n="${5:-8}"; want="${6:-}"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o ConnectTimeout=20 -o LogLevel=ERROR -o BatchMode=yes -p "$port" "root@$host" "$@"; }
size=$(run_ssh "stat -c %s '$src'")
[ -n "$want" ] || want=$(run_ssh "sha256sum '$src' | cut -d' ' -f1")
mkdir -p "$(dirname "$dst")"
# Chunks are written in place into one preallocated $dst.part (no second copy: local disk is tight).
chunk=$(( (size + n - 1) / n ))
for attempt in 1 2 3; do
  rm -f "$dst.part"; truncate -s "$size" "$dst.part"
  pids=()
  for i in $(seq 0 $((n - 1))); do
    off=$(( i * chunk )); [ "$off" -ge "$size" ] && break
    len=$(( size - off < chunk ? size - off : chunk ))
    ( run_ssh "dd if='$src' bs=4M iflag=skip_bytes,count_bytes skip=$off count=$len status=none" |
        dd of="$dst.part" bs=4M oflag=seek_bytes seek=$off conv=notrunc status=none ) &
    pids+=($!)
  done
  for pid in "${pids[@]}"; do wait "$pid" || true; done
  got=$(sha256sum "$dst.part" | cut -d' ' -f1)
  if [ "$got" = "$want" ]; then
    mv "$dst.part" "$dst"; echo "$want  $(basename "$dst")" > "$dst.sha256"
    echo "FETCHED $(basename "$dst") $size bytes sha256 ok"; exit 0
  fi
  echo "digest mismatch on attempt $attempt: retrying $src"
done
rm -f "$dst.part"
echo "FAIL: $src"; exit 1
