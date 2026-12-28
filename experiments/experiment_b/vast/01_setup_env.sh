#!/usr/bin/env bash
# Step 1: pinned uv; CUDA training environment (B05/B06) and/or vLLM environment (prompting, B06 generation);
# unit tests; bundle file digests. Usage: 01_setup_env.sh [--train] [--vllm]
source "$(dirname "$0")/common.sh"
if ! command -v uv >/dev/null || [ "$(uv --version | awk '{print $2}')" != "$UV_VERSION" ]; then
  python3 -m pip install --quiet "uv==$UV_VERSION" \
    || python3 -m pip install --user --break-system-packages --quiet "uv==$UV_VERSION"
fi
cd "$EXP_DIR"
for flag in "$@"; do
  case "$flag" in
    --train)
      uv sync --locked --extra cu126 2>&1 | tail -3
      uv run --locked --extra cu126 python -c "import torch; assert torch.cuda.is_available(); print('train env: torch', torch.__version__, torch.version.cuda, torch.cuda.get_device_name(0), 'bf16', torch.cuda.is_bf16_supported())" | tee -a "$LOG_DIR/env.txt"
      uv run --locked --extra cu126 python -m pytest -q 2>&1 | tail -1 | tee -a "$LOG_DIR/env.txt" ;;
    --vllm)
      UV_PROJECT_ENVIRONMENT=.venv-vllm uv sync --locked --extra vllm 2>&1 | tail -3
      .venv-vllm/bin/python -c "import torch, vllm; assert torch.cuda.is_available(); print('vllm env: torch', torch.__version__, 'vllm', vllm.__version__)" | tee -a "$LOG_DIR/env.txt" ;;
    *) echo "unknown option $flag" >&2; exit 2 ;;
  esac
done
(cd "$ROOT_DIR" && sha256sum -c --quiet <(python3 -c "
import json; m=json.load(open('GPU_BUNDLE_MANIFEST.json'))
print('\n'.join(f'{h}  {p}' for p,h in m['files'].items()))") && echo "bundle files OK" | tee -a "$LOG_DIR/env.txt")
