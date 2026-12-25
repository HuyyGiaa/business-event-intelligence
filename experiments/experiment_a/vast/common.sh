#!/usr/bin/env bash
# Shared settings for the Experiment A Vast.ai scripts (instance side). Source it; do not run it.
set -euo pipefail
VAST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXP_DIR="$(dirname "$VAST_DIR")"
ROOT_DIR="$(cd "$EXP_DIR/../.." && pwd)"
UV_VERSION="0.13.13"
QWEN_REVISION="1cfa9a7208912126459214e8b04321603b3df60c"
export PATH="$HOME/.local/bin:$PATH"
export SE363_REPO_ROOT="$ROOT_DIR"
export SE363_DATA_BUNDLE="$ROOT_DIR/data/phase3/experiment_a/gpu_bundle/train_dev_v1"
export HF_HOME="${HF_HOME:-/workspace/hf_home}"          # persistent model cache shared by runs on this instance
export SE363_VLLM_PYTHON="$EXP_DIR/.venv-vllm/bin/python"
# Many-core hosts: unbounded torch/OpenMP CPU threads oversubscribe (pytest took > 20 min on a 128-thread host).
threads=$(nproc); [ "$threads" -gt 16 ] && threads=16
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-$threads}" MKL_NUM_THREADS="${MKL_NUM_THREADS:-$threads}"
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
LOG_DIR="$ROOT_DIR/experiments/outputs/experiment_a/_instance_logs"
mkdir -p "$LOG_DIR" "$HF_HOME"
expa() { (cd "$EXP_DIR" && uv run --locked --extra cu126 se363-exp-a "$@"); }
