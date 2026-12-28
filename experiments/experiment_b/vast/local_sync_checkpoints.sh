#!/usr/bin/env bash
# Local, during training (started by scheduler.py every ~30 min): copy the selected checkpoint(s) of the running
# B05/B06 full run to the laptop so that a lost instance does not lose the best model (Experiment A lesson).
# best.pt (model weights of the best epoch) for both phases; B06 also last.pt (small LoRA state: resume).
# The file is snapshotted on the instance first (atomic copy), hashed there, streamed, hashed here; the local copy
# is replaced only when the digests match. One copy per phase is kept.
# Usage: local_sync_checkpoints.sh HOST PORT ID
set -euo pipefail
host="$1"; port="$2"; id="$3"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o ConnectTimeout=20 -o LogLevel=ERROR -o BatchMode=yes -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
remote_out="/workspace/bei/experiments/outputs/experiment_b"
run=$(run_ssh "ls -td $remote_out/${id}_*/run_*-full 2>/dev/null | head -1" || true)
[ -n "$run" ] || { echo "no full run yet"; exit 0; }
files="best.pt"; [ "$id" != B05 ] && files="best.pt last.pt"   # B05R: resume checkpoint too (owner 2026-12-28)
for phase in inner refit; do
  for f in $files; do
    src="$run/checkpoints/$phase/$f"
    meta=$(run_ssh "[ -f '$src' ] && stat -c '%Y %s' '$src'" || true)
    [ -n "$meta" ] || continue
    dst_dir="$root/data/phase3/experiment_b/campaign/checkpoint_sync/$id/$(basename "$run")/$phase"
    mkdir -p "$dst_dir"
    [ -f "$dst_dir/$f.meta" ] && [ "$(cat "$dst_dir/$f.meta")" = "$meta" ] && { echo "$phase/$f unchanged"; continue; }
    snap="/workspace/sync_snapshot_${id}_${phase}_$f"
    digest=$(run_ssh "cp '$src' '$snap' && sha256sum '$snap' | cut -d' ' -f1")
    if "$(dirname "$0")/pfetch.sh" "$host" "$port" "$snap" "$dst_dir/$f.part" 8 "$digest" >/dev/null; then
      got="$digest"; rm -f "$dst_dir/$f.part.sha256"
    else
      got=""
    fi
    run_ssh "rm -f '$snap'" || true
    if [ "$got" = "$digest" ]; then
      mv "$dst_dir/$f.part" "$dst_dir/$f"
      echo "$digest  $f" > "$dst_dir/$f.sha256"
      echo "$meta" > "$dst_dir/$f.meta"
      echo "SYNCED $id $phase/$f $(du -h "$dst_dir/$f" | cut -f1) $(date -u +%FT%TZ)"
    else
      rm -f "$dst_dir/$f.part"; echo "digest mismatch $phase/$f (retry next round)"
    fi
  done
done
