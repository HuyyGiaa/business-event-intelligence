#!/usr/bin/env bash
# Shared settings for the Vast.ai scripts. Source it; do not run it.
set -euo pipefail
VAST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXP_DIR="$(dirname "$VAST_DIR")"
ROOT_DIR="$(cd "$EXP_DIR/../.." && pwd)"
CONFIG="configs/baseline_v1_vllm.toml"
UV_VERSION="0.13.13"
MODEL_REPO="Qwen/Qwen3-4B"
MODEL_REVISION="1cfa9a7208912126459214e8b04321603b3df60c"
MODEL_DIR="$ROOT_DIR/data/models/Qwen3-4B/$MODEL_REVISION"
LOG_DIR="$ROOT_DIR/data/phase3/initial_baseline/vast_logs"
mkdir -p "$LOG_DIR"
export PATH="$HOME/.local/bin:$PATH"
export HF_HUB_DISABLE_TELEMETRY=1
export VLLM_NO_USAGE_STATS=1
export DO_NOT_TRACK=1
baseline() { (cd "$EXP_DIR" && uv run --locked --extra vllm se363-baseline "$@" --config "$CONFIG"); }
