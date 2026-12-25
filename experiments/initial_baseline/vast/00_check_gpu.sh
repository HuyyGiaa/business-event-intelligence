#!/usr/bin/env bash
# Step 2: check the GPU, driver/CUDA, BF16 support, disk and memory before installing anything.
source "$(dirname "$0")/common.sh"
command -v nvidia-smi >/dev/null || { echo "FAIL: nvidia-smi not found"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader | tee "$LOG_DIR/gpu.txt"
# "CUDA Version: X.Y" (older drivers) or "CUDA UMD Version: X.Y" (driver >= 610)
cuda=$(nvidia-smi | sed -n 's/.*CUDA \(UMD \)\{0,1\}Version: \([0-9.]*\).*/\2/p' | head -1)
mem=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
cap=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)
free_gb=$(df -BG --output=avail "$ROOT_DIR" | tail -1 | tr -dc '0-9')
echo "driver CUDA: $cuda | VRAM MiB: $mem | compute capability: $cap | free disk GB: $free_gb"
ok=1
# torch 2.14.0 in uv.lock ships CUDA 13.0 runtime wheels: the driver must support CUDA >= 13.0.
awk -v v="$cuda" 'BEGIN{split(v,a,"."); exit !(a[1]>13 || (a[1]==13 && a[2]>=0))}' || { echo "FAIL: driver CUDA $cuda < 13.0"; ok=0; }
[ "${mem:-0}" -ge 23000 ] || { echo "FAIL: less than 24 GB VRAM"; ok=0; }
awk -v c="$cap" 'BEGIN{exit !(c>=8.0)}' || { echo "FAIL: compute capability $cap < 8.0 (no BF16)"; ok=0; }
[ "${free_gb:-0}" -ge 60 ] || { echo "FAIL: less than 60 GB free disk"; ok=0; }
[ "$ok" = 1 ] && echo "GPU CHECK OK" || exit 1
