#!/usr/bin/env bash
# Step 3: one experiment = preflight -> GPU smoke test with the real checkpoint -> full run, each packaged;
# with --export also the model artifact of the full run (export -> reload check on this GPU -> tar).
# Usage: 03_run_experiment.sh <NOTEBOOK> [--seed N] [--export] [--resume <full_run_id>]
# Progress for the local scheduler: $QUEUE_DIR/<NOTEBOOK>.phase (one line) and <NOTEBOOK>.done (exit code + files).
# Run it under tmux/nohup so an ssh disconnect does not stop it. A02/A03 need HF_TOKEN in this shell's
# environment (read -rs HF_TOKEN && export HF_TOKEN); it is never written anywhere.
source "$(dirname "$0")/common.sh"
nb="$1"; shift || true
seed=(); export_artifact=0; resume=""
while [ $# -gt 0 ]; do
  case "$1" in
    --seed) seed=(--seed "$2"); shift 2 ;;
    --export) export_artifact=1; shift ;;
    --resume) resume="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
log="$LOG_DIR/${nb}.log"
QUEUE_DIR="$ROOT_DIR/experiments/outputs/experiment_a/_queue"
mkdir -p "$QUEUE_DIR"
rm -f "$QUEUE_DIR/$nb.done"
phase() { echo "$1 $(date -u +%FT%TZ)" > "$QUEUE_DIR/$nb.phase"; echo "== phase $1 $(date -u +%FT%TZ)"; }
finish() {
  code=$?
  { echo "exit=$code"; echo "ended=$(date -u +%FT%TZ)"; cat "$QUEUE_DIR/$nb.files" 2>/dev/null || true; } > "$QUEUE_DIR/$nb.done"
  [ "$code" = 0 ] && phase DONE || phase FAILED
}
trap finish EXIT
{
  echo "== $(date -u +%FT%TZ) $nb"
  extra=()
  # PhoBERT is gated. Either HF_TOKEN is in this shell's environment (checked online), or the pinned snapshot was
  # shipped into $HF_HOME/hub by vast/local_send_phobert.sh: then run offline and verify its file digests.
  case "$nb" in A02_*|A03_*)
    if [ -f "$HF_HOME/hub/models--vinai--phobert-base/SE363_SHA256SUMS" ]; then
      export HF_HUB_OFFLINE=1
      (cd "$HF_HOME/hub/models--vinai--phobert-base" && sha256sum -c --quiet SE363_SHA256SUMS) && echo "PhoBERT shipped snapshot OK"
    else
      extra=(--require-phobert)
    fi ;;
  esac
  phase PREFLIGHT
  expa preflight --min-disk-gib 20 "${extra[@]}"
  if [ -n "$resume" ]; then
    phase TRAINING
    expa run-notebook "$nb" --profile full --resume "$resume" "${seed[@]}"
  else
    phase GPU_SMOKE
    expa run-notebook "$nb" --profile gpu_smoke "${seed[@]}"
    echo "== gpu_smoke done $(date -u +%FT%TZ)"
    phase TRAINING
    expa run-notebook "$nb" --profile full "${seed[@]}"
  fi
  echo "== full done $(date -u +%FT%TZ)"
  out="$ROOT_DIR/experiments/outputs/experiment_a"
  prefix="${nb%%_*}"
  run_dir=$(ls -td "$out"/"${prefix}"_*/run_*-full | head -1)
  status=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['status'])" "$run_dir/run_manifest.json")
  [ "$status" = completed ] || { echo "full run status is $status"; exit 1; }
  pkg="$(dirname "$run_dir")/_packages/$(basename "$run_dir").tar.gz"
  echo "run=${pkg#"$out"/}" > "$QUEUE_DIR/$nb.files"
  if [ "$export_artifact" = 1 ]; then
    phase EXPORTING
    art_root="$ROOT_DIR/experiments/model_artifacts/experiment_a"
    expa export-artifact "$run_dir"
    art="$art_root/$(basename "$(dirname "$run_dir")")/${run_dir##*/run_}"
    phase VERIFYING_GPU
    expa verify-artifact "$art" --device cuda --run-dir "$run_dir"   # identical Dev predictions required
    tarball="$art_root/_packages/${prefix}_${run_dir##*/run_}.tar"
    mkdir -p "$art_root/_packages"
    tar -C "$(dirname "$art")" -cf "$tarball" "$(basename "$art")"
    sha256sum "$tarball" | sed "s#  .*/#  #" > "$tarball.sha256"
    echo "artifact=${tarball#"$art_root"/}" >> "$QUEUE_DIR/$nb.files"
  fi
  ls -1 "$out"/*/_packages/*.tar.gz
} 2>&1 | tee -a "$log"
exit "${PIPESTATUS[0]}"
