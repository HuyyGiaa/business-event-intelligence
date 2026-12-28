#!/usr/bin/env bash
# Step 3: one experiment = gpu_smoke -> full (or --resume <run_id> of an interrupted full run), each packaged.
# Prompting tasks run in the vLLM environment, B05/B06 in the CUDA training environment.
# Progress for the scheduler: $QUEUE_DIR/<ID>.phase and <ID>.done (exit code + files to download).
# Run under tmux so an ssh disconnect does not stop it. Usage: 03_run_task.sh <ID> [--resume <run_id>] [--skip-smoke]
source "$(dirname "$0")/common.sh"
id="$1"; shift || true
resume=""; smoke=1
while [ $# -gt 0 ]; do
  case "$1" in
    --resume) resume="$2"; shift 2 ;;
    --skip-smoke) smoke=0; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
log="$LOG_DIR/${id}.log"
rm -f "$QUEUE_DIR/$id.done" "$QUEUE_DIR/$id.files"
phase() { echo "$1 $(date -u +%FT%TZ)" > "$QUEUE_DIR/$id.phase"; echo "== phase $1 $(date -u +%FT%TZ)"; }
finish() {
  code=$?
  { echo "exit=$code"; echo "ended=$(date -u +%FT%TZ)"; cat "$QUEUE_DIR/$id.files" 2>/dev/null || true; } > "$QUEUE_DIR/$id.done"
  [ "$code" = 0 ] && phase DONE || phase FAILED
}
trap finish EXIT
case "$id" in B05|B05R|B06|BX02) runner=expb ;; *) runner=expb_vllm ;; esac
{
  echo "== $(date -u +%FT%TZ) $id deadline=${SE363_DEADLINE_UTC:-none}"
  if [ -n "$resume" ]; then
    phase TRAINING
    (export SE363_RESUME_RUN_ID="$resume"; $runner run "$id" --profile full)
  else
    if [ "$smoke" = 1 ]; then phase GPU_SMOKE; $runner run "$id" --profile gpu_smoke; fi
    phase RUNNING
    $runner run "$id" --profile full
  fi
  run_dir=$(ls -td "$OUT_DIR"/"${id}"_*/run_*-full | head -1)
  status=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['status'])" "$run_dir/run_manifest.json")
  [ "$status" = completed ] || { echo "full run status is $status"; exit 1; }
  pkg="$(dirname "$run_dir")/_packages/$(basename "$run_dir").tar.gz"
  echo "run=${pkg#"$OUT_DIR"/}" > "$QUEUE_DIR/$id.files"
  case "$id" in B05|B05R|B06|BX02)
    phase PACKAGING_ARTIFACTS
    art_root="$ROOT_DIR/experiments/model_artifacts/experiment_b"
    mkdir -p "$art_root/_packages"
    for art in "$art_root/$(basename "$(dirname "$run_dir")")/${run_dir##*/run_}"__*; do
      (cd "$art" && sha256sum -c --quiet SHA256SUMS) || { echo "artifact checksums differ: $art"; exit 1; }
      tarball="$art_root/_packages/${id}_$(basename "$art").tar"
      tar -C "$(dirname "$art")" -cf "$tarball" "$(basename "$art")"
      sha256sum "$tarball" | sed "s#  .*/#  #" > "$tarball.sha256"
      echo "artifact=${tarball#"$art_root"/}" >> "$QUEUE_DIR/$id.files"
    done ;;
  esac
} 2>&1 | tee -a "$log"
exit "${PIPESTATUS[0]}"
