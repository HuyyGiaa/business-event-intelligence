#!/usr/bin/env bash
# Local: download every packaged run of an instance, verify archive checksums, unpack into the outputs tree,
# verify SHA256SUMS of each run and check the required artifacts. Destroy the instance only if this prints
# "ALL RUNS VERIFIED". Usage: local_fetch_verify.sh HOST PORT
set -euo pipefail
host="$1"; port="$2"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
dest="$root/experiments/outputs/experiment_a"
stage="$dest/_downloads/$(date -u +%Y%m%dT%H%M%SZ)_${host}"
mkdir -p "$stage"
remote_out=/workspace/bei/experiments/outputs/experiment_a
list=$(run_ssh "cd $remote_out && ls -1 */_packages/*.tar.gz */_packages/*.sha256 _instance_logs/* 2>/dev/null")
for f in $list; do
  mkdir -p "$stage/$(dirname "$f")"
  run_ssh "cat $remote_out/$f" > "$stage/$f"
done
cd "$root/experiments/experiment_a"
uv run --locked --extra cpu python - "$stage" "$dest" <<'PY'
import hashlib, json, sys, tarfile
from pathlib import Path
from se363_experiment_a.runs import verify_checksums
stage, dest = Path(sys.argv[1]), Path(sys.argv[2])
REQUIRED = ["config.json", "run_manifest.json", "SHA256SUMS", "executed_notebook.ipynb", "metrics/summary.json",
            "metrics/dev_metrics.json", "metrics/dev_article_metrics.jsonl"]
TRAINED = ["metrics/training_history.jsonl", "metrics/training_summary.json", "metrics/gpu_preflight.json",
           "figures/loss_curves.png", "figures/validation_f1_curve.png", "figures/learning_rate_curve.png"]
problems, done = [], []
for pkg in sorted(stage.glob("*/_packages/*.tar.gz")):
    want = (pkg.parent / (pkg.name + ".sha256")).read_text().split()[0]
    if hashlib.sha256(pkg.read_bytes()).hexdigest() != want:
        problems.append(f"{pkg.name}: archive checksum differs"); continue
    exp = pkg.parent.parent.name
    with tarfile.open(pkg) as t:
        top = {m.name.split("/")[0] for m in t.getmembers()}
        assert len(top) == 1, pkg
        run_dir = dest / exp / top.pop()
        if run_dir.exists():  # fetched earlier from this instance: never overwritten, re-verified
            bad = verify_checksums(run_dir)
            (problems.append(f"{run_dir.name}: present locally but checksums differ {bad}") if bad
             else done.append(f"{exp}/{run_dir.name} (already present, re-verified)"))
            continue
        t.extractall(dest / exp, filter="data")
    bad = verify_checksums(run_dir)
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    need = REQUIRED + (TRAINED if manifest.get("profile") == "full" and exp[:3] not in ("A05", "A07") else [])
    if exp.startswith("A08"):
        need = [n for n in need if n != "figures/validation_f1_curve.png"]  # selected on Dev loss
    missing = [n for n in need if not (run_dir / n).exists()]
    status = manifest.get("status")
    ok_status = status == ("completed" if manifest.get("profile") == "full" else "smoke_completed")
    if bad or missing or not ok_status:
        problems.append(f"{exp}/{run_dir.name}: checksum={bad} missing={missing} status={status}")
    else:
        done.append(f"{exp}/{run_dir.name} ({manifest.get('profile')}, {status})")
print("\n".join("OK  " + d for d in done))
if problems:
    print("\n".join("BAD " + p for p in problems)); sys.exit(1)
print("ALL RUNS VERIFIED")
PY
