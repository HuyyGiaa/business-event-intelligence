#!/usr/bin/env bash
# Step 3: one experiment = preflight -> GPU smoke test with the real checkpoint -> full run, each packaged.
# Usage: 03_run_experiment.sh <NOTEBOOK> [--resume <full_run_id>]   (notebook names: experiments/notebooks/experiment_a)
# Run it under tmux/nohup so an ssh disconnect does not stop it. A02/A03 need HF_TOKEN in this shell's
# environment (read -rs HF_TOKEN && export HF_TOKEN); it is never written anywhere.
source "$(dirname "$0")/common.sh"
nb="$1"; shift || true
log="$LOG_DIR/${nb}.log"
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
  expa preflight --min-disk-gib 20 "${extra[@]}"
  if [ "${1:-}" = "--resume" ]; then
    expa run-notebook "$nb" --profile full --resume "$2"
  else
    expa run-notebook "$nb" --profile gpu_smoke
    echo "== gpu_smoke done $(date -u +%FT%TZ)"
    expa run-notebook "$nb" --profile full
  fi
  echo "== full done $(date -u +%FT%TZ)"
  ls -1 "$ROOT_DIR"/experiments/outputs/experiment_a/*/_packages/*.tar.gz
} 2>&1 | tee -a "$log"
