#!/usr/bin/env bash
# Step 0: GPU, driver CUDA (>= 13.0 for the vLLM environment), BF16, VRAM, disk. Usage: 00_check_gpu.sh [min_disk_gb]
source "$(dirname "$0")/common.sh"
min_disk="${1:-60}"
command -v nvidia-smi >/dev/null || { echo "FAIL: nvidia-smi not found"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader | tee "$LOG_DIR/gpu.txt"
cuda=$(nvidia-smi | sed -n 's/.*CUDA \(UMD \)\{0,1\}Version: \([0-9.]*\).*/\2/p' | head -1)
mem=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
cap=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)
n=$(nvidia-smi --query-gpu=name --format=csv,noheader | wc -l)
free_gb=$(df -BG --output=avail "$ROOT_DIR" | tail -1 | tr -dc '0-9')
echo "gpus: $n | driver CUDA: $cuda | VRAM MiB: $mem | compute capability: $cap | free disk GB: $free_gb"
ok=1
[ "$n" = 1 ] || { echo "FAIL: expected exactly 1 GPU"; ok=0; }
awk -v v="$cuda" 'BEGIN{split(v,a,"."); exit !(a[1]>=13)}' || { echo "FAIL: driver CUDA $cuda < 13.0"; ok=0; }
[ "${mem:-0}" -ge 23000 ] || { echo "FAIL: less than 24 GB VRAM"; ok=0; }
awk -v c="$cap" 'BEGIN{exit !(c>=8.0)}' || { echo "FAIL: compute capability $cap < 8.0 (no BF16)"; ok=0; }
[ "${free_gb:-0}" -ge "$min_disk" ] || { echo "FAIL: less than $min_disk GB free disk"; ok=0; }
[ "$ok" = 1 ] && echo "GPU CHECK OK" || exit 1
