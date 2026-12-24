#!/usr/bin/env bash
# Local: download the gated PhoBERT-base snapshot at the pinned revision with the local Hugging Face login (the
# owner accepted the model terms with that account), and send it into the instance's HF cache so A02/A03 run
# offline: no token ever goes to the instance. Usage: local_send_phobert.sh HOST PORT
set -euo pipefail
host="$1"; port="$2"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
exp="$(cd "$(dirname "$0")/.." && pwd)"
stage="$(cd "$exp/../.." && pwd)/data/phase3/experiment_a/phobert_snapshot"
mkdir -p "$stage"
(cd "$exp" && uv run --locked --extra cpu python - "$stage" <<'PY'
import sys
from huggingface_hub import snapshot_download
from se363_experiment_a.hf_access import REPO, REVISION
snapshot_download(REPO, revision=REVISION, cache_dir=sys.argv[1],
                  ignore_patterns=["*.h5", "*.msgpack", "tf_*", "flax_*"])
PY
)
cd "$stage/models--vinai--phobert-base"
# Xet-backed downloads leave blobs as symlinks into a shared store outside this folder: make every blob a real
# file, and check each LFS blob (named by its sha256) against its name.
for b in blobs/*; do
  if [ -L "$b" ]; then cp --remove-destination "$(readlink -f "$b")" "$b"; fi
  n=$(basename "$b")
  if [ ${#n} = 64 ]; then [ "$(sha256sum "$b" | cut -d' ' -f1)" = "$n" ] || { echo "FAIL: $b sha256 differs from its LFS name"; exit 1; }; echo "LFS blob OK: $n"; fi
done
[ -z "$(find . -type l ! -path './snapshots/*')" ] || { echo "FAIL: symlinks left outside snapshots/"; exit 1; }
[ -z "$(find -L snapshots -type l)" ] || { echo "FAIL: broken snapshot symlink"; exit 1; }
find . -type f ! -name SE363_SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SE363_SHA256SUMS
grep -qE '\bhf_[A-Za-z0-9]{30,}\b' -r . && { echo "token-like string in snapshot, not sending"; exit 1; }
cat SE363_SHA256SUMS
pkg="$stage/phobert_ce23bbd.tar"
rm -f "$pkg"; tar -cf "$pkg" .
want=$(sha256sum "$pkg" | cut -d' ' -f1)
run_ssh 'cat > /workspace/phobert_ce23bbd.tar' < "$pkg"
run_ssh "set -e; [ \"\$(sha256sum /workspace/phobert_ce23bbd.tar | cut -d' ' -f1)\" = $want ] || { echo 'FAIL: upload differs'; exit 1; }
  d=/workspace/hf_home/hub/models--vinai--phobert-base; rm -rf \$d; mkdir -p \$d; tar -xf /workspace/phobert_ce23bbd.tar -C \$d
  cd \$d && sha256sum -c --quiet SE363_SHA256SUMS && [ -z \"\$(find -L snapshots -type l)\" ] && echo 'PhoBERT snapshot on instance OK'"
