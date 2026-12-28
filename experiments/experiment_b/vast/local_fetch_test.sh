#!/usr/bin/env bash
# Local: download the Final Test predictions package, check its digest, unpack into outputs/experiment_b/_final
# (never overwriting) and check every prediction file against its recorded sha256 and the Test ids.
# Prints "TEST FETCHED" on success; only then may the instance be released. Usage: local_fetch_test.sh HOST PORT
set -euo pipefail
host="$1"; port="$2"
run_ssh() { ssh ${VAST_SSH_KEY:+-i "$VAST_SSH_KEY"} -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 \
  -o ConnectTimeout=20 -o LogLevel=ERROR -p "$port" "root@$host" "$@"; }
root="$(cd "$(dirname "$0")/../../.." && pwd)"
final="$root/experiments/outputs/experiment_b/_final"
remote="/workspace/bei/experiments/outputs/experiment_b"
stage="$root/experiments/outputs/experiment_b/_downloads/$(date -u +%Y%m%dT%H%M%SZ)_test"
mkdir -p "$stage"
run_ssh "cat $remote/_queue/test.done" > "$stage/done.txt"
grep -q '^exit=0$' "$stage/done.txt" || { echo "Test task did not finish cleanly"; exit 1; }
src="$remote/_final/_packages/test_predictions.tar.gz"
run_ssh "cat '$src.sha256'" > "$stage/test_predictions.tar.gz.sha256"
"$(dirname "$0")/pfetch.sh" "$host" "$port" "$src" "$stage/test_predictions.tar.gz" 4 "$(cut -d' ' -f1 "$stage/test_predictions.tar.gz.sha256")"
(cd "$stage" && sha256sum -c --quiet test_predictions.tar.gz.sha256)
[ -e "$final/test" ] && { echo "FAIL: $final/test exists (never overwritten)"; exit 1; }
tar -C "$final" -xzf "$stage/test_predictions.tar.gz"
cd "$root/experiments/experiment_b"
uv run --locked --extra cpu python - "$final" <<'PY'
import hashlib, json, sys
from pathlib import Path
final = Path(sys.argv[1])
frozen_sha = (final / "frozen_evaluation_manifest.json.sha256").read_text().split()[0]
ids = [json.loads(l)["article_id"] for l in (final.parents[3] / "data/phase3/splits/v1/test.jsonl").open()]
out = {}
for d in sorted((final / "test").iterdir()):
    info = json.loads((d / "metrics/test_prediction_run.json").read_text())
    p = d / "predictions/test_predictions.jsonl"
    rows = [json.loads(l) for l in p.open()]
    out[d.name] = {
        "sha_ok": hashlib.sha256(p.read_bytes()).hexdigest() == info["predictions_sha256"],
        "frozen_ok": info["frozen_manifest_sha256"] == frozen_sha,
        "ids_ok": [r["article_id"] for r in rows] == ids,
        "labels_loaded": info["reference_labels_loaded"],
        "events": sum(len(r.get("events", [])) for r in rows),
    }
print(json.dumps(out, indent=1))
assert all(v["sha_ok"] and v["frozen_ok"] and v["ids_ok"] and not v["labels_loaded"] for v in out.values())
print("TEST FETCHED")
PY
