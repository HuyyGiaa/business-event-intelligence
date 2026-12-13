#!/usr/bin/env bash
# Verify Phase 2 objects, Delta readbacks, replay and host continuity without deletion.
set -Eeuo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
namespace="se363-storage"
bucket="se363-lakehouse"
endpoint="http://127.0.0.1:8333"
evidence_dir="$repo_root/data/phase2/evidence"
mkdir -p "$evidence_dir"
port_forward_pid=""

cleanup() {
  if [[ -n "$port_forward_pid" ]] && kill -0 "$port_forward_pid" 2>/dev/null; then
    kill "$port_forward_pid" 2>/dev/null || true
    wait "$port_forward_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT

secret_value() {
  kubectl --namespace "$namespace" get secret se363-seaweedfs-s3 \
    -o "jsonpath={.data.$1}" | base64 --decode
}
export AWS_ACCESS_KEY_ID="$(secret_value writer_access_key)"
export AWS_SECRET_ACCESS_KEY="$(secret_value writer_secret_key)"
export AWS_DEFAULT_REGION="us-east-1"

kubectl --namespace "$namespace" port-forward service/seaweedfs-all-in-one 8333:8333 \
  >"$evidence_dir/phase2-port-forward.log" 2>&1 &
port_forward_pid=$!
for _ in $(seq 1 30); do
  curl -fsS "$endpoint/status" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "$endpoint/status" >/dev/null

aws_cli=("$HOME/.local/bin/uvx" --from awscli==1.46.3 aws --endpoint-url "$endpoint")
"${aws_cli[@]}" s3api head-bucket --bucket "$bucket"
"${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix landing/worldbank/worldbank-pilot-001/ --output json \
  >"$evidence_dir/landing-objects.json"
"${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix merged/phase2-batch-001/ --output json \
  >"$evidence_dir/merged-objects.json"
"${aws_cli[@]}" s3 cp "s3://$bucket/merged/phase2-batch-001/manifest.json" \
  "$evidence_dir/batch-manifest.json" --only-show-errors
"${aws_cli[@]}" s3 cp "s3://$bucket/merged/phase2-batch-001/articles.jsonl" \
  "$evidence_dir/batch-articles.jsonl" --only-show-errors

jq -e '.input_records == 32 and .valid_records == 32 and .rejected_records == 0' \
  "$evidence_dir/batch-manifest.json" >/dev/null

kubectl --namespace "$namespace" logs job/se363-bronze-readback \
  | grep '^{' | tail -1 >"$evidence_dir/bronze-readback.json"
kubectl --namespace "$namespace" logs job/se363-silver-readback \
  | grep '^{' | tail -1 >"$evidence_dir/silver-readback.json"
jq -e '.record_count == 32 and .distinct_ingestion_ids == 32' \
  "$evidence_dir/bronze-readback.json" >/dev/null
jq -e '.record_count == 32 and .logical_revision_count == 32' \
  "$evidence_dir/silver-readback.json" >/dev/null

"${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix bronze/news_articles/ --output json >"$evidence_dir/bronze-objects.json"
"${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix silver/articles/ --output json >"$evidence_dir/silver-objects.json"

bronze_version="$("${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix bronze/news_articles/_delta_log/ --query 'Contents[].Key' --output text \
  | tr '\t' '\n' | sed -nE 's#.*_delta_log/([0-9]{20})\.json#\1#p' | sort -n | tail -1)"
silver_version="$("${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" \
  --prefix silver/articles/_delta_log/ --query 'Contents[].Key' --output text \
  | tr '\t' '\n' | sed -nE 's#.*_delta_log/([0-9]{20})\.json#\1#p' | sort -n | tail -1)"
[[ -n "$bronze_version" && -n "$silver_version" ]]
bronze_version="$((10#$bronze_version))"
silver_version="$((10#$silver_version))"

PYTHONPATH="$repo_root/src" python3 -m se363_collectors.historical.report \
  --bronze-readback "$evidence_dir/bronze-readback.json" \
  --silver-readback "$evidence_dir/silver-readback.json" \
  --batch-manifest "$evidence_dir/batch-manifest.json" \
  --batch-jsonl "$evidence_dir/batch-articles.jsonl" \
  --bronze-version "$bronze_version" --silver-version "$silver_version" \
  --output "$evidence_dir/campaign-report.json"
"${aws_cli[@]}" s3 cp "$evidence_dir/campaign-report.json" \
  "s3://$bucket/reports/phase2/campaign-report.json" --only-show-errors

sha256sum --check "$evidence_dir/worldbank-input-before.sha256"
/snap/docker/current/bin/docker ps -a --format '{{.Names}}\t{{.Status}}' | sort \
  >"$evidence_dir/docker-after.txt"
normalize_docker_status() {
  sed -E \
    -e 's/\tUp .+ \(healthy\)$/\tUp (healthy)/' \
    -e 's/\tUp .+$/\tUp/' \
    -e 's/\tExited \(([0-9]+)\) .+$/\tExited (\1)/'
}
normalize_docker_status <"$evidence_dir/docker-before.txt" \
  >"$evidence_dir/docker-before-normalized.txt"
normalize_docker_status <"$evidence_dir/docker-after.txt" \
  >"$evidence_dir/docker-after-normalized.txt"
diff -u "$evidence_dir/docker-before-normalized.txt" \
  "$evidence_dir/docker-after-normalized.txt"
kubectl wait --for=condition=Ready nodes --all --timeout=2m
kubectl --namespace kube-system rollout status deployment/coredns --timeout=2m
kubectl --namespace "$namespace" rollout status deployment/seaweedfs-all-in-one --timeout=2m
kubectl get jobs,pods --namespace "$namespace" -l se363.io/phase=historical-data-platform -o wide

printf 'bronze_delta_version=%s\nsilver_delta_version=%s\n' \
  "$bronze_version" "$silver_version"
printf '%s\n' 'PHASE_2_LIVE_ACCEPTANCE_PASSED'
