#!/usr/bin/env bash
# Build local images and run the bounded Phase 2 Kubernetes acceptance sequence.
set -Eeuo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
namespace="se363-storage"
docker_cli="/snap/docker/current/bin/docker"
image_dir="$repo_root/data/phase2/images"
evidence_dir="$repo_root/data/phase2/evidence"
mkdir -p "$image_dir" "$evidence_dir"

action="${1:-all}"
if [[ "$action" != "build" && "$action" != "deploy" && "$action" != "all" ]]; then
  echo "Usage: $0 [build|deploy|all]" >&2
  exit 2
fi

build_images() {
  [[ -x "$docker_cli" ]] || { echo "Docker Snap CLI not found: $docker_cli" >&2; exit 1; }
  "$docker_cli" ps -a --format '{{.Names}}\t{{.Status}}' | sort >"$evidence_dir/docker-before.txt"
  sha256sum "$repo_root/data/p1-2b/worldbank-final-bronze.jsonl" \
    >"$evidence_dir/worldbank-input-before.sha256"
  "$docker_cli" build --file "$repo_root/infra/docker/collectors/Dockerfile" \
    --tag se363-collectors:phase2 "$repo_root"
  "$docker_cli" build --file "$repo_root/infra/docker/spark-processing/Dockerfile" \
    --tag se363-spark-processing:phase2 "$repo_root"
  "$docker_cli" save --output "$image_dir/se363-collectors-phase2.tar" \
    se363-collectors:phase2
  "$docker_cli" save --output "$image_dir/se363-spark-processing-phase2.tar" \
    se363-spark-processing:phase2
  sha256sum "$image_dir"/*.tar >"$evidence_dir/image-tars.sha256"
  echo "Images built and saved under $image_dir"
}

require_node_images() {
  local missing=0 image
  for image in se363-collectors:phase2 se363-spark-processing:phase2; do
    if ! kubectl get node -o json | jq -e --arg image "$image" \
      '.items[].status.images[].names[] | select(. == $image or endswith("/" + $image))' >/dev/null; then
      printf 'Node containerd does not contain %s\n' "$image" >&2
      missing=1
    fi
  done
  if [[ "$missing" -ne 0 ]]; then
    cat >&2 <<EOF
Import the already-built image archives from an owner terminal, then rerun deploy:
  sudo ctr --namespace k8s.io images import $image_dir/se363-collectors-phase2.tar
  sudo ctr --namespace k8s.io images import $image_dir/se363-spark-processing-phase2.tar
  $0 deploy
No Kubernetes data or existing Docker objects need to be deleted.
EOF
    exit 42
  fi
}

require_campaign_capacity() {
  local active parallelism
  active="$(kubectl --namespace "$namespace" get jobs \
    -l se363.io/phase=historical-data-platform -o json \
    | jq '[.items[] | (.status.active // 0)] | add // 0')"
  [[ "$active" -eq 0 ]] || {
    printf 'Another Phase 2 campaign has %s active task(s); refusing overlap\n' "$active" >&2
    exit 43
  }
  parallelism="$(kubectl create --dry-run=client \
    -f "$repo_root/infra/kubernetes/phase2/collector-job.yaml" -o json \
    | jq -rs '[.[] | select(.kind == "Job") | .spec.parallelism][0]')"
  [[ "$parallelism" -ge 1 && "$parallelism" -le 5 ]] || {
    printf 'Collector Job parallelism must be between 1 and 5, got %s\n' "$parallelism" >&2
    exit 44
  }
}

wait_job() {
  local job="$1"
  kubectl --namespace "$namespace" wait --for=condition=complete "job/$job" --timeout=20m
  kubectl --namespace "$namespace" logs "job/$job" | tee "$evidence_dir/$job.log"
}

create_delta_job() {
  local name="$1" mode="$2"
  sed -e "0,/name: se363-delta-s3-acceptance/s//name: $name/" \
      -e "/- name: MODE/{n;s/value: write/value: $mode/;}" \
    "$repo_root/infra/kubernetes/phase2/spark-delta-acceptance-job.yaml" \
    | kubectl create -f -
  wait_job "$name"
}

clone_job() {
  local source="$1" target="$2"
  kubectl --namespace "$namespace" get job "$source" -o json \
    | jq --arg target "$target" '
        .metadata.name = $target
        | del(.metadata.uid,.metadata.resourceVersion,.metadata.creationTimestamp,.metadata.generation,.metadata.managedFields)
        | del(.status)
        | .spec.selector = null
        | .spec.template.metadata.labels = {"app.kubernetes.io/part-of":"se363","se363.io/phase":"historical-data-platform"}
      ' \
    | kubectl create -f -
}

deploy_phase2() {
  kubectl wait --for=condition=Ready nodes --all --timeout=2m
  kubectl --namespace "$namespace" rollout status deployment/seaweedfs-all-in-one --timeout=2m
  require_node_images

  create_delta_job se363-delta-write write
  create_delta_job se363-delta-replay replay
  create_delta_job se363-delta-readback readback

  require_campaign_capacity
  kubectl apply -f "$repo_root/infra/kubernetes/phase2/campaign-rbac.yaml"
  sed "s#/opt/se363-repo#$repo_root#" "$repo_root/infra/kubernetes/phase2/collector-job.yaml" \
    | kubectl apply -f -
  wait_job se363-historical-collectors
  clone_job se363-historical-collectors se363-historical-collectors-replay
  wait_job se363-historical-collectors-replay

  kubectl apply -f "$repo_root/infra/kubernetes/phase2/merge-job.yaml"
  wait_job se363-historical-merge
  kubectl apply -f "$repo_root/infra/kubernetes/phase2/spark-historical-job.yaml"
  wait_job se363-spark-historical
  clone_job se363-spark-historical se363-spark-historical-replay
  wait_job se363-spark-historical-replay
  kubectl apply -f "$repo_root/infra/kubernetes/phase2/spark-readback-jobs.yaml"
  wait_job se363-bronze-readback
  wait_job se363-silver-readback
}

if [[ "$action" == "build" || "$action" == "all" ]]; then
  build_images
fi
if [[ "$action" == "deploy" || "$action" == "all" ]]; then
  deploy_phase2
fi
