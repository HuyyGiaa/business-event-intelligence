#!/usr/bin/env bash
# Steps 8-9 (LOCAL side): download the results, verify integrity, evaluate locally (annotations stay local).
# Usage: vast/local_fetch_and_finalize.sh <ssh-host> <ssh-port> <remote-tarball-path> <gpu-hourly-usd>
set -euo pipefail
host=$1; port=$2; remote=$3; price=$4
EXP_DIR="$(cd "$(dirname "$0")/.." && pwd)"; ROOT_DIR="$(cd "$EXP_DIR/../.." && pwd)"
dest="$ROOT_DIR/data/phase3/initial_baseline/downloads"; mkdir -p "$dest"
# ssh + cat instead of scp: the Vast base image has no sftp-server (scp failed on 2026-12-24)
name=$(basename "$remote")
ssh -p "$port" "root@$host" "cat '$remote'" > "$dest/$name"
ssh -p "$port" "root@$host" "cat '$remote.sha256'" > "$dest/$name.sha256"
cd "$dest"
[ "$(sha256sum "$name" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$name.sha256")" ] || { echo "TARBALL CHECKSUM MISMATCH"; exit 1; }
tar -xzf "$name"; dir="${name%.tar.gz}"
(cd "$EXP_DIR" && uv run --locked --extra tokenizer se363-baseline checksums --dir "$dest/$dir" --verify)
for d in smoke_train5_vllm_bf16 dev_vllm_bf16; do
  target="$ROOT_DIR/data/phase3/initial_baseline/$d"
  mkdir -p "$target"
  for f in "$dest/$dir/$d"/*; do
    [ -e "$target/$(basename "$f")" ] && ! cmp -s "$f" "$target/$(basename "$f")" && \
      { echo "REFUSING to overwrite different $target/$(basename "$f")"; exit 1; }
    cp -n "$f" "$target/"
  done
done
cd "$EXP_DIR"
uv run --locked --extra tokenizer se363-baseline finalize --smoke --config configs/baseline_v1_vllm.toml --gpu-hourly-usd "$price"
uv run --locked --extra tokenizer se363-baseline finalize --split dev --config configs/baseline_v1_vllm.toml --gpu-hourly-usd "$price"
echo "Evaluation written to data/phase3/initial_baseline/dev_vllm_bf16/"
