#!/usr/bin/env bash
# Shared settings for the Experiment B Vast.ai scripts (instance side). Source it; do not run it.
set -euo pipefail
VAST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXP_DIR="$(dirname "$VAST_DIR")"
ROOT_DIR="$(cd "$EXP_DIR/../.." && pwd)"
UV_VERSION="0.13.13"
export PATH="$HOME/.local/bin:$PATH"
export SE363_REPO_ROOT="$ROOT_DIR"
export SE363_DATA_BUNDLE="$ROOT_DIR/data/phase3/experiment_b/gpu_bundle/train_dev_v1"
export HF_HOME="${HF_HOME:-/workspace/hf_home}"
export SE363_VLLM_PYTHON="$EXP_DIR/.venv-vllm/bin/python"
threads=$(nproc); [ "$threads" -gt 16 ] && threads=16   # many-core hosts oversubscribe (Experiment A)
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-$threads}" MKL_NUM_THREADS="${MKL_NUM_THREADS:-$threads}"
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
OUT_DIR="$ROOT_DIR/experiments/outputs/experiment_b"
QUEUE_DIR="$OUT_DIR/_queue"
LOG_DIR="$OUT_DIR/_instance_logs"
mkdir -p "$LOG_DIR" "$QUEUE_DIR" "$HF_HOME"
# Budget: the scheduler writes the instance deadline (start + role cap) and a control file; the trainer
# checks both before every epoch (se363_experiment_b.budget.EpochGuard).
export SE363_CONTROL_FILE="$QUEUE_DIR/control.json"
if [ -f "$QUEUE_DIR/deadline_utc" ]; then export SE363_DEADLINE_UTC="$(cat "$QUEUE_DIR/deadline_utc")"; fi
expb() { (cd "$EXP_DIR" && uv run --locked --extra cu126 se363-exp-b "$@"); }
expb_vllm() { (cd "$EXP_DIR" && "$SE363_VLLM_PYTHON" -m se363_experiment_b.cli "$@"); }
