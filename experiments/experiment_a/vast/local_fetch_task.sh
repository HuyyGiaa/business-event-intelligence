#!/usr/bin/env bash
# Local: download one finished task of an instance (its run package and, if any, its model artifact tar),
# check the archive digests, unpack (never overwriting), verify the run's SHA256SUMS and the artifact's
# SHA256SUMS. Prints "TASK FETCHED" on success. Usage: local_fetch_task.sh HOST PORT NOTEBOOK
set -euo pipefail
host="$1"; port="$2"; nb="$3"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o ConnectTimeout=20 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
out_local="$root/experiments/outputs/experiment_a"
art_local="$root/experiments/model_artifacts/experiment_a"
remote="/workspace/bei/experiments"
stage="$out_local/_downloads/$(date -u +%Y%m%dT%H%M%SZ)_${nb}"
mkdir -p "$stage"
files=$(run_ssh "cat $remote/outputs/experiment_a/_queue/$nb.done")
echo "$files" > "$stage/done.txt"
grep -q '^exit=0$' "$stage/done.txt" || { echo "task did not finish cleanly"; exit 1; }
fetch() {  # remote path, local path; retried, then checked against the .sha256 written on the instance
  local src="$1" dst="$2" n
  mkdir -p "$(dirname "$dst")"
  for n in 1 2 3 4; do
    run_ssh "cat '$src.sha256'" > "$dst.sha256" && run_ssh "cat '$src'" > "$dst" &&
      (cd "$(dirname "$dst")" && sha256sum -c --quiet "$(basename "$dst").sha256") && return 0
    echo "retry $n: $src"; sleep 10
  done
  return 1
}
run_rel=$(sed -n 's/^run=//p' "$stage/done.txt")
art_rel=$(sed -n 's/^artifact=//p' "$stage/done.txt")
fetch "$remote/outputs/experiment_a/$run_rel" "$stage/run/$(basename "$run_rel")"
[ -n "$art_rel" ] && fetch "$remote/model_artifacts/experiment_a/$art_rel" "$stage/artifact/$(basename "$art_rel")"
cd "$root/experiments/experiment_a"
uv run --locked --extra cpu python - "$stage" "$out_local" "$art_local" "$run_rel" "${art_rel:-}" <<'PY'
import json, sys, tarfile
from pathlib import Path
from se363_experiment_a.artifacts import check_sums
from se363_experiment_a.runs import verify_checksums
stage, out_local, art_local, run_rel, art_rel = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5]
exp = run_rel.split("/")[0]
pkg = stage / "run" / Path(run_rel).name
with tarfile.open(pkg) as t:
    top = {m.name.split("/")[0] for m in t.getmembers()}
    assert len(top) == 1
    run_dir = out_local / exp / top.pop()
    if not run_dir.exists():
        t.extractall(out_local / exp, filter="data")
bad = verify_checksums(run_dir)
status = json.loads((run_dir / "run_manifest.json").read_text())["status"]
result = {"run_dir": str(run_dir), "run_checksums_ok": not bad, "status": status}
if art_rel:
    tar_path = stage / "artifact" / Path(art_rel).name
    with tarfile.open(tar_path) as t:
        top = {m.name.split("/")[0] for m in t.getmembers()}
        assert len(top) == 1
        name = top.pop()
        target = art_local / exp / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            t.extractall(target.parent, filter="data")
    sums = check_sums(target)
    result.update(artifact_dir=str(target), artifact_checksums=sums)
ok = result["run_checksums_ok"] and status == "completed" and (not art_rel or result["artifact_checksums"]["passed"])
(stage / "fetch_result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
print("TASK FETCHED" if ok else "TASK FETCH FAILED")
sys.exit(0 if ok else 1)
PY
