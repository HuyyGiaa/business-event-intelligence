#!/usr/bin/env bash
# Verify Kubernetes networking and authenticated SeaweedFS persistence after Pod recreation.
set -Eeuo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
owner_home="$(getent passwd "$(id -un)" | cut -d: -f6)"
state_dir="$owner_home/.local/state/se363-phase1"
evidence_dir="$state_dir/evidence"
docker_cli=/snap/docker/current/bin/docker
mkdir -p "$evidence_dir"
exec > >(tee -a "$evidence_dir/phase1-acceptance.log") 2>&1
if [ ! -x "$docker_cli" ]; then
  echo "Expected Snap Docker CLI at $docker_cli." >&2
  exit 1
fi

export KUBECONFIG="$owner_home/.kube/config"
namespace="se363-storage"
service="seaweedfs-all-in-one"
bucket="se363-lakehouse"
object_key="landing/smoke-test/phase1-smoke.jsonl"
endpoint="http://127.0.0.1:8333"
smoke_dir="$(mktemp -d)"
pf_pid=""

stop_port_forward() {
  if [ -n "$pf_pid" ] && kill -0 "$pf_pid" 2>/dev/null; then
    kill "$pf_pid" 2>/dev/null || true
    wait "$pf_pid" 2>/dev/null || true
  fi
  pf_pid=""
}
cleanup() {
  stop_port_forward
  rm -rf -- "$smoke_dir"
}
trap cleanup EXIT

start_port_forward() {
  stop_port_forward
  kubectl --namespace "$namespace" port-forward --address 127.0.0.1 \
    "service/$service" 8333:8333 >"$evidence_dir/port-forward.log" 2>&1 &
  pf_pid=$!
  for _ in $(seq 1 30); do
    if curl -fsS "$endpoint/status" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "S3 port-forward did not become ready." >&2
  exit 1
}

secret_value() {
  kubectl --namespace "$namespace" get secret se363-seaweedfs-s3 \
    -o "jsonpath={.data.$1}" | base64 --decode
}

export AWS_ACCESS_KEY_ID="$(secret_value writer_access_key)"
export AWS_SECRET_ACCESS_KEY="$(secret_value writer_secret_key)"
export AWS_DEFAULT_REGION="us-east-1"
aws_cli=("$owner_home/.local/bin/uvx" --from awscli==1.46.3 aws --endpoint-url "$endpoint")

printf '%s\n' '{"source":"synthetic","event":"phase1-s3-persistence","schema_version":"1.0"}' \
  >"$smoke_dir/original.jsonl"
original_sha="$(sha256sum "$smoke_dir/original.jsonl" | awk '{print $1}')"
printf 'original_sha256=%s\n' "$original_sha"

start_port_forward
anonymous_status="$(curl -sS -o "$smoke_dir/anonymous-response" -w '%{http_code}' \
  -X PUT --data-binary "@$smoke_dir/original.jsonl" \
  "$endpoint/$bucket/landing/smoke-test/anonymous-write.jsonl")"
printf 'anonymous_write_http_status=%s\n' "$anonymous_status"
if [ "$anonymous_status" != 403 ]; then
  echo "Expected anonymous S3 write rejection HTTP 403; received $anonymous_status." >&2
  exit 1
fi

"${aws_cli[@]}" s3api head-bucket --bucket "$bucket"
"${aws_cli[@]}" s3 cp "$smoke_dir/original.jsonl" "s3://$bucket/$object_key" --only-show-errors
"${aws_cli[@]}" s3api list-objects-v2 --bucket "$bucket" --prefix landing/smoke-test/ \
  --query 'Contents[].{Key:Key,Size:Size}' --output json
"${aws_cli[@]}" s3 cp "s3://$bucket/$object_key" "$smoke_dir/before-recreate.jsonl" --only-show-errors
before_sha="$(sha256sum "$smoke_dir/before-recreate.jsonl" | awk '{print $1}')"
printf 'before_recreate_sha256=%s\n' "$before_sha"
[ "$before_sha" = "$original_sha" ]

old_uid="$(kubectl --namespace "$namespace" get pod \
  -l app.kubernetes.io/component=seaweedfs-all-in-one \
  -o jsonpath='{.items[0].metadata.uid}')"
kubectl delete pod --namespace "$namespace" \
  -l app.kubernetes.io/component=seaweedfs-all-in-one --wait=true
kubectl --namespace "$namespace" rollout status deployment/seaweedfs-all-in-one --timeout=10m
new_uid="$(kubectl --namespace "$namespace" get pod \
  -l app.kubernetes.io/component=seaweedfs-all-in-one \
  -o jsonpath='{.items[0].metadata.uid}')"
if [ "$old_uid" = "$new_uid" ]; then
  echo "SeaweedFS Pod UID did not change." >&2
  exit 1
fi

start_port_forward
"${aws_cli[@]}" s3api head-bucket --bucket "$bucket"
"${aws_cli[@]}" s3 cp "s3://$bucket/$object_key" "$smoke_dir/after-recreate.jsonl" --only-show-errors
after_sha="$(sha256sum "$smoke_dir/after-recreate.jsonl" | awk '{print $1}')"
printf 'after_recreate_sha256=%s\n' "$after_sha"
[ "$after_sha" = "$original_sha" ]

kubectl wait --for=condition=Ready nodes --all --timeout=2m
kubectl wait --for=condition=Available tigerastatus/calico --timeout=2m
kubectl --namespace kube-system rollout status deployment/coredns --timeout=2m
kubectl --namespace calico-system rollout status daemonset/calico-node --timeout=2m
kubectl --namespace "$namespace" rollout status deployment/seaweedfs-all-in-one --timeout=2m
bad_pods="$(kubectl get pods -A -o json | jq -r '
  .items[]
  | select(.status.phase != "Running" and .status.phase != "Succeeded")
  | "\(.metadata.namespace)/\(.metadata.name)=\(.status.phase)"
')"
if [ -n "$bad_pods" ]; then
  printf 'Unhealthy Kubernetes Pod phases:\n%s\n' "$bad_pods" >&2
  exit 1
fi
[ "$(kubectl get pv se363-seaweedfs-pv -o jsonpath='{.status.phase}')" = Bound ]
[ "$(kubectl --namespace "$namespace" get pvc se363-seaweedfs-data -o jsonpath='{.status.phase}')" = Bound ]

kubectl get nodes -o wide
kubectl get pods -A -o wide
kubectl --namespace "$namespace" get service,pvc
kubectl get pv se363-seaweedfs-pv
kubectl --namespace "$namespace" get deployment seaweedfs-all-in-one \
  -o jsonpath='requests={.spec.template.spec.containers[0].resources.requests} limits={.spec.template.spec.containers[0].resources.limits}{"\n"}'
free -h
df -hT /
kubectl --namespace "$namespace" exec deployment/seaweedfs-all-in-one -- du -sh /data
"$docker_cli" info --format 'Containers={{.Containers}} Running={{.ContainersRunning}} Root={{.DockerRootDir}}'
"$docker_cli" network ls
"$docker_cli" volume ls
getent hosts kubernetes.io
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader

printf '%s\n' 'K8S_SINGLE_NODE_READY'
printf '%s\n' 'SEAWEEDFS_OBJECT_STORAGE_READY'
printf '%s\n' 'LIVE_K8S_STORAGE_ACCEPTANCE_PASSED'
