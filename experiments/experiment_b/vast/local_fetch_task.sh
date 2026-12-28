#!/usr/bin/env bash
# Local: download one finished task of an instance (its run package and every model artifact tar), check the
# archive digests, unpack (never overwriting), verify the run's SHA256SUMS and each artifact's SHA256SUMS.
# Prints "TASK FETCHED" on success; only then may the instance be released. Usage: local_fetch_task.sh HOST PORT ID
set -euo pipefail
host="$1"; port="$2"; id="$3"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o ConnectTimeout=20 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
out_local="$root/experiments/outputs/experiment_b"
art_local="$root/experiments/model_artifacts/experiment_b"
remote="/workspace/bei/experiments"
stage="$out_local/_downloads/$(date -u +%Y%m%dT%H%M%SZ)_${id}"
mkdir -p "$stage"
run_ssh "cat $remote/outputs/experiment_b/_queue/$id.done" > "$stage/done.txt"
grep -q '^exit=0$' "$stage/done.txt" || { echo "task did not finish cleanly"; exit 1; }
fetch() {  # remote path, local path; retried, then checked against the .sha256 written on the instance
  local src="$1" dst="$2" n
  mkdir -p "$(dirname "$dst")"
  local want
  for n in 1 2 3 4; do
    want=$(run_ssh "cut -d' ' -f1 '$src.sha256'") &&
      "$(dirname "$0")/pfetch.sh" "$host" "$port" "$src" "$dst" 8 "$want" &&
      (cd "$(dirname "$dst")" && sha256sum -c --quiet "$(basename "$dst").sha256") && return 0
    echo "retry $n: $src"; sleep 10
  done
  return 1
}
run_rel=$(sed -n 's/^run=//p' "$stage/done.txt")
fetch "$remote/outputs/experiment_b/$run_rel" "$stage/run/$(basename "$run_rel")"
for art_rel in $(sed -n 's/^artifact=//p' "$stage/done.txt"); do
  fetch "$remote/model_artifacts/experiment_b/$art_rel" "$stage/artifact/$(basename "$art_rel")"
done
cd "$root/experiments/experiment_b"
uv run --locked --extra cpu python - "$stage" "$out_local" "$art_local" "$run_rel" <<'PY'
import json, sys, tarfile
from pathlib import Path
from se363_experiment_a.runs import verify_checksums
from se363_experiment_b.artifacts import check_sums
stage, out_local, art_local, run_rel = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
exp = run_rel.split("/")[0]
with tarfile.open(stage / "run" / Path(run_rel).name) as t:
    top = {m.name.split("/")[0] for m in t.getmembers()}
    assert len(top) == 1
    run_dir = out_local / exp / top.pop()
    if not run_dir.exists():
        t.extractall(out_local / exp, filter="data")
bad = verify_checksums(run_dir)
status = json.loads((run_dir / "run_manifest.json").read_text())["status"]
result = {"run_dir": str(run_dir), "run_checksums_ok": not bad, "status": status, "artifacts": {}}
for tar_path in sorted((stage / "artifact").glob("*.tar")):
    with tarfile.open(tar_path) as t:
        top = {m.name.split("/")[0] for m in t.getmembers()}
        assert len(top) == 1
        target = art_local / exp / top.pop()
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            t.extractall(target.parent, filter="data")
    result["artifacts"][str(target)] = check_sums(target)
from se363_experiment_b.artifacts import verify
from se363_experiment_b.checks import check_run
result["run_check"] = check_run(run_dir)
for art in list(result["artifacts"]):
    rep = verify(Path(art), "cpu", run_dir, 2)
    result["artifacts"][art]["local_reload"] = {"passed": rep["passed"], "report": rep["report_path"]}
ok = (result["run_checksums_ok"] and status == "completed" and result["run_check"]["passed"]
      and all(a["passed"] and a["local_reload"]["passed"] for a in result["artifacts"].values()))
(stage / "fetch_result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
print("TASK FETCHED" if ok else "TASK FETCH FAILED")
sys.exit(0 if ok else 1)
PY
