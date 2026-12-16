#!/usr/bin/env bash
# Run one bounded five-source full-text crawl batch: run-fulltext-batch.sh TASKS.json JOB_NAME
# Refuses to overlap another active Phase 2 job; never deletes data or earlier Jobs.
set -Eeuo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
repo_root="$(cd "$here/../../.." && pwd -P)"
namespace="se363-storage"
tasks="${1:?tasks json}"; job="${2:?job name}"
jq -e 'length >= 1 and length <= 5' "$tasks" >/dev/null || { echo "1-5 tasks required" >&2; exit 2; }
active="$(kubectl -n "$namespace" get jobs -l se363.io/phase=historical-data-platform -o json \
  | jq '[.items[] | (.status.active // 0)] | add // 0')"
[[ "$active" -eq 0 ]] || { echo "another Phase 2 job is active ($active); refusing overlap" >&2; exit 43; }
count="$(jq length "$tasks")"
kubectl -n "$namespace" create configmap "$job-tasks" --from-file=tasks.json="$tasks" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create --dry-run=client -f "$here/fulltext-crawl-job.yaml" -o json \
  | jq -s --arg job "$job" --arg root "$repo_root" --argjson n "$count" '
      [.[] | select(.kind == "Job")][0]
      | .metadata.name = $job
      | .spec.completions = $n | .spec.parallelism = $n
      | .spec.template.spec.volumes |= map(if .name == "tasks" then .configMap.name = ($job + "-tasks") else . end
          | if .hostPath then .hostPath.path |= sub("^/opt/se363-repo"; $root) else . end)' \
  | kubectl create -f -
kubectl -n "$namespace" wait --for=condition=complete "job/$job" --timeout=60m \
  || kubectl -n "$namespace" get pods -l job-name="$job"
mkdir -p "$here/../../../data/phase2/evidence"
kubectl -n "$namespace" logs -l job-name="$job" --tail=-1 --prefix \
  >"$here/../../../data/phase2/evidence/$job.log" || true
