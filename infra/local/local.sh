#!/usr/bin/env bash
# Run the Phase 2 crawl -> merge -> Bronze/Silver pipeline locally, without Kubernetes.
# Usage: local.sh up | crawl TASKS.json | merge BATCH_ID | spark BATCH_ID | check | snapshot | down
set -Eeuo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
repo="$(cd "$here/../.." && pwd -P)"
env_file="$here/.env"
docker="${DOCKER:-docker}"
bucket="se363-lakehouse"
spark_image="se363-spark-processing:phase2"

usage() { sed -n '2,3p' "${BASH_SOURCE[0]}" | sed 's/^# //' >&2; exit 2; }
compose() { "$docker" compose --env-file "$env_file" -f "$here/docker-compose.yml" "$@"; }
load_env() {
  [[ -f "$env_file" ]] || { echo "run '$0 up' first" >&2; exit 2; }
  set -a; source "$env_file"; set +a
  endpoint="http://127.0.0.1:${S3_PORT:-18333}"
}
collector() { (cd "$repo" && PYTHONPATH=src uv run -q --project infra/docker/collectors --locked "$@"); }

up() {
  if [[ ! -f "$env_file" ]]; then
    (umask 077; printf 'AWS_ACCESS_KEY_ID=se363%s\nAWS_SECRET_ACCESS_KEY=%s\nS3_PORT=%s\n' \
      "$(openssl rand -hex 6)" "$(openssl rand -hex 24)" "${S3_PORT:-18333}" >"$env_file")
  fi
  load_env
  compose up -d
  collector python - "${endpoint#http://}" "$bucket" <<'PY'
import os, sys, time
from minio import Minio
client = Minio(sys.argv[1], os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"],
               secure=False, region="us-east-1")
for attempt in range(30):
    try:
        if not client.bucket_exists(sys.argv[2]):
            client.make_bucket(sys.argv[2])
        break
    except Exception:
        if attempt == 29:
            raise
        time.sleep(2)
print(f"storage ready: {sys.argv[2]} at {sys.argv[1]}")
PY
}

crawl() {
  local tasks count index name out failed=0 pids=()
  tasks="$(realpath "$1")"; name="$(basename "$tasks" .json)"
  count="$(jq 'if type == "array" and length >= 1 and length <= 5 then length else error("1-5 tasks required") end' "$tasks")"
  out="$repo/data/phase2/local/$name"; mkdir -p "$out"
  for ((index = 0; index < count; index++)); do
    collector python -m se363_collectors.cli historical-crawl-indexed --tasks-file "$tasks" \
      --task-index "$index" --endpoint "$endpoint" --bucket "$bucket" --minimum-interval 1 \
      >"$out/task-$index.out" 2>"$out/task-$index.log" &
    pids+=("$!")
  done
  echo "crawling $count source(s); logs: $out"
  for index in "${!pids[@]}"; do
    wait "${pids[$index]}" || { failed=1; echo "task $index failed or was blocked: $out/task-$index.log" >&2; }
    head -n 1 "$out/task-$index.out" \
      | jq -c '{source, status, fulltext_valid, rejected, stop_reason}' || true
  done
  return "$failed"
}

merge() {
  local key keys args=()
  keys="$(collector python - "$endpoint" "$bucket" <<'PY'
import sys
from se363_collectors.historical.storage import S3ObjectStore
store = S3ObjectStore(endpoint_url=sys.argv[1], bucket=sys.argv[2])
print("\n".join(k for k in store.list_prefix("landing/") if k.endswith("/manifest.json")))
PY
)"
  [[ -n "$keys" ]] || { echo "no completed crawl in landing/" >&2; exit 1; }
  while read -r key; do args+=(--manifest-key "$key"); done <<<"$keys"
  collector python -m se363_collectors.cli historical-merge "${args[@]}" \
    --batch-id "$1" --endpoint "$endpoint" --bucket "$bucket" \
    | jq -c '{batch_id, valid_records, duplicate_records, rejected_records}'
}

spark_submit() {
  "$docker" run --rm --network se363-local_storage \
    -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_REGION=us-east-1 \
    -e AWS_DEFAULT_REGION=us-east-1 "$spark_image" \
    --master 'local[2]' \
    --packages io.delta:delta-spark_2.12:3.3.2,org.apache.hadoop:hadoop-aws:3.3.4 \
    --conf spark.jars.ivy=/opt/spark/ivy --conf spark.driver.memory="${SPARK_MEMORY:-2g}" \
    --conf spark.sql.shuffle.partitions=4 \
    --conf spark.hadoop.fs.s3a.endpoint=http://seaweedfs:8333 \
    --conf spark.hadoop.fs.s3a.path.style.access=true \
    --conf spark.hadoop.fs.s3a.connection.ssl.enabled=false \
    --conf spark.hadoop.fs.s3a.impl=org.apache.hadoop.fs.s3a.S3AFileSystem \
    --conf spark.hadoop.fs.s3a.aws.credentials.provider=com.amazonaws.auth.EnvironmentVariableCredentialsProvider \
    --conf spark.delta.logStore.class=org.apache.spark.sql.delta.storage.S3SingleDriverLogStore \
    "/opt/se363/src/se363_data_platform/streaming/$1" "${@:2}"
}

spark() {
  "$docker" image inspect "$spark_image" >/dev/null 2>&1 || "$docker" build \
    --file "$repo/infra/docker/spark-processing/Dockerfile" --tag "$spark_image" "$repo"
  mkdir -p "$repo/data/phase2/local"
  spark_submit historical_app.py --input "s3a://$bucket/merged/$1/articles.jsonl" \
    --published-from 2024-01-01 --published-to "${PUBLISHED_TO:-2026-12-12}" --max-records 10000 \
    --bronze-path "s3a://$bucket/bronze/news_articles" --silver-path "s3a://$bucket/silver/articles" \
    --checkpoint-path "s3a://$bucket/checkpoints/phase2/bronze-to-silver" \
    --publication-state-path "s3a://$bucket/checkpoints/phase2/publication-state" \
    2>"$repo/data/phase2/local/spark-$1.log" | grep '^{'
}

# Export Silver to a gitignored JSON file and print counts per source.
check() {
  local out="$repo/data/phase2/local/silver.json"
  mkdir -p "$(dirname "$out")"
  spark_submit silver_readback.py --table-path "s3a://$bucket/silver/articles" \
    2>"$repo/data/phase2/local/silver-readback.log" | grep '^{' >"$out"
  jq '{total: .record_count, by_source: (.rows | group_by(.source)
      | map({key: .[0].source, value: length}) | from_entries)}' "$out"
  echo "Silver exported to $out"
}

# Freeze the Silver export from `check` into data/phase3/dataset/{articles.jsonl,manifest.json}.
snapshot() {
  collector python "$here/snapshot.py" --silver-export "$repo/data/phase2/local/silver.json" \
    --output-dir "$repo/data/phase3/dataset" --endpoint "$endpoint" --bucket "$bucket" \
    --git-commit "$(git -C "$repo" rev-parse HEAD)"
}

case "${1:-}" in
  up) up ;;
  crawl|merge|spark) [[ $# -eq 2 ]] || usage; load_env; "$1" "$2" ;;
  check) load_env; check ;;
  snapshot) load_env; snapshot ;;
  down) load_env; compose down ;;
  *) usage ;;
esac
