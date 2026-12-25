#!/usr/bin/env bash
# Step 1: install the pinned uv and the vLLM environment from uv.lock, then check CUDA from Python.
source "$(dirname "$0")/common.sh"
if ! command -v uv >/dev/null || [ "$(uv --version | awk '{print $2}')" != "$UV_VERSION" ]; then
  # plain pip inside a venv image; --user --break-system-packages on a PEP 668 system Python
  python3 -m pip install --quiet "uv==$UV_VERSION" \
    || python3 -m pip install --user --break-system-packages --quiet "uv==$UV_VERSION"
fi
(cd "$ROOT_DIR/experiments/initial_baseline" && uv sync --locked --extra vllm) 2>&1 | tail -5
(cd "$EXP_DIR" && uv run --locked --extra vllm python - <<'PY'
import torch, vllm
assert torch.cuda.is_available(), "CUDA is not available to torch"
print("torch", torch.__version__, "cuda", torch.version.cuda, "| vllm", vllm.__version__)
print("device", torch.cuda.get_device_name(0), "capability", torch.cuda.get_device_capability(0))
print("bf16 supported", torch.cuda.is_bf16_supported())
PY
) | tee "$LOG_DIR/env.txt"
(cd "$EXP_DIR" && uv run --locked --extra vllm pytest -q) | tail -2 | tee -a "$LOG_DIR/env.txt"
