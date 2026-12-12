#!/usr/bin/env bash
# Install pinned Calico and persistent SeaweedFS, then run Phase 1 acceptance.
set -Eeuo pipefail

if [ "${EUID}" -eq 0 ]; then
  echo "Run this script as the desktop user, not root." >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
owner_home="$(getent passwd "$(id -un)" | cut -d: -f6)"
state_dir="$owner_home/.local/state/se363-phase1"
docker_cli=/snap/docker/current/bin/docker
render_dir="$state_dir/rendered"
chart_dir="$state_dir/charts"
mkdir -p "$render_dir" "$chart_dir"
log_file="$state_dir/deploy-phase1.log"
exec > >(tee -a "$log_file") 2>&1

export KUBECONFIG="$owner_home/.kube/config"
helm_bin="$owner_home/.local/bin/helm"
if [ ! -x "$helm_bin" ]; then
  echo "Pinned Helm 3.22.2 was not found at $helm_bin." >&2
  exit 1
fi
if [[ "$($helm_bin version --short)" != v3.22.2+* ]]; then
  echo "Helm version is not 3.22.2." >&2
  exit 1
fi

kubectl cluster-info
kubectl get nodes -o wide
if [ ! -x "$docker_cli" ]; then
  echo "Expected Snap Docker CLI at $docker_cli." >&2
  exit 1
fi

calico_chart="$chart_dir/tigera-operator-v3.33.1.tgz"
calico_crd_chart="$chart_dir/projectcalico.org.v3-v3.33.1.tgz"
seaweed_chart="$chart_dir/seaweedfs-4.57.0.tgz"
curl -fsSLo "$calico_chart" https://github.com/projectcalico/calico/releases/download/v3.33.1/tigera-operator-v3.33.1.tgz
curl -fsSLo "$calico_crd_chart" https://github.com/projectcalico/calico/releases/download/v3.33.1/projectcalico.org.v3-v3.33.1.tgz
curl -fsSLo "$seaweed_chart" https://seaweedfs.github.io/seaweedfs/helm/seaweedfs-4.57.0.tgz
printf '%s  %s\n' cf1f816efc484fbe0a21a54718e92f0375dd8593ae97567a51730ac759f90828 "$calico_chart" | sha256sum -c -
printf '%s  %s\n' 9c85b80934e8759b75ceec4831925b379ca72e3946b7c659c0458b6c4b1ba478 "$calico_crd_chart" | sha256sum -c -
printf '%s  %s\n' aefbe7191e2ec30cc2e5d2af45bcf18646dc96792e9ecd35c4c8d73e657fcbb1 "$seaweed_chart" | sha256sum -c -

"$helm_bin" lint "$calico_crd_chart" --kube-version 1.37.4
"$helm_bin" template calico-crds "$calico_crd_chart" \
  --kube-version 1.37.4 \
  --api-versions admissionregistration.k8s.io/v1/MutatingAdmissionPolicy \
  >"$render_dir/calico-crds.yaml"
grep -q 'name: installations.operator.tigera.io' "$render_dir/calico-crds.yaml"
if grep -q 'admissionregistration.k8s.io/v1beta1' "$render_dir/calico-crds.yaml"; then
  echo "Rendered Calico CRDs use an API version not served by Kubernetes 1.37." >&2
  exit 1
fi
kubectl apply --server-side -f "$render_dir/calico-crds.yaml"
kubectl wait --for=condition=Established crd/installations.operator.tigera.io --timeout=2m
kubectl wait --for=condition=Established crd/tigerastatuses.operator.tigera.io --timeout=2m

"$helm_bin" lint "$calico_chart" -f "$repo_root/infra/kubernetes/calico/values.yaml"
"$helm_bin" template tigera-operator "$calico_chart" \
  --namespace tigera-operator --kube-version 1.37.4 \
  -f "$repo_root/infra/kubernetes/calico/values.yaml" \
  >"$render_dir/calico.yaml"
grep -q 'cidr: 10.244.0.0/16' "$render_dir/calico.yaml"
"$helm_bin" upgrade --install tigera-operator "$calico_chart" \
  --namespace tigera-operator --create-namespace --wait --timeout 10m \
  -f "$repo_root/infra/kubernetes/calico/values.yaml"

kubectl --namespace tigera-operator rollout status deployment/tigera-operator --timeout=5m
calico_status_deadline=$((SECONDS + 120))
until kubectl get tigerastatus calico >/dev/null 2>&1; do
  if [ "$SECONDS" -ge "$calico_status_deadline" ]; then
    echo "Timed out waiting for the Calico Tigerastatus resource." >&2
    exit 1
  fi
  sleep 2
done
kubectl wait --for=condition=Available tigerastatus/calico --timeout=10m
kubectl wait --for=condition=Ready nodes --all --timeout=10m
kubectl --namespace kube-system rollout status deployment/coredns --timeout=10m
kubectl get pods -A -o wide
"$docker_cli" ps -a --no-trunc --format '{{.ID}} {{.Names}}' \
  | sort >"$state_dir/snap-docker-inventory-after-calico.txt"
"$docker_cli" volume ls --format '{{.Name}}' \
  | sort >"$state_dir/snap-docker-volumes-after-calico.txt"
"$docker_cli" network ls --no-trunc --format '{{.ID}} {{.Name}} {{.Driver}} {{.Scope}}' \
  | sort >"$state_dir/snap-docker-networks-after-calico.txt"
for subject in inventory volumes networks; do
  if ! cmp -s "$state_dir/snap-docker-$subject-before.txt" \
    "$state_dir/snap-docker-$subject-after-calico.txt"; then
    echo "Snap Docker $subject changed during Calico setup; stopping." >&2
    diff -u "$state_dir/snap-docker-$subject-before.txt" \
      "$state_dir/snap-docker-$subject-after-calico.txt" || true
    exit 1
  fi
done
while IFS=' ' read -r container_id started_at restart_count; do
  [ -n "$container_id" ] || continue
  current="$("$docker_cli" inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$container_id")"
  if [ "$current" != "$container_id $started_at $restart_count" ]; then
    echo "A baseline Snap Docker container restarted or stopped during Calico setup: $container_id" >&2
    exit 1
  fi
done <"$state_dir/snap-docker-running-baseline.txt"

"$helm_bin" lint "$seaweed_chart" -f "$repo_root/infra/kubernetes/storage/seaweedfs-values.yaml"
patched_seaweed_chart="$(mktemp -d "$chart_dir/seaweedfs-4.57.0-patched.XXXXXX")"
tar -xzf "$seaweed_chart" -C "$patched_seaweed_chart" --strip-components=1
# Chart 4.57.0 renders this credential hook whenever All-in-One is enabled,
# even with SFTP disabled. Neutralize only that unused template in the verified copy.
install -m 0644 /dev/null "$patched_seaweed_chart/templates/sftp/sftp-secret.yaml"
"$helm_bin" lint "$patched_seaweed_chart" \
  -f "$repo_root/infra/kubernetes/storage/seaweedfs-values.yaml"
seaweed_render="$render_dir/seaweedfs.yaml"
"$helm_bin" template seaweedfs "$patched_seaweed_chart" \
  --namespace se363-storage --kube-version 1.37.4 \
  -f "$repo_root/infra/kubernetes/storage/seaweedfs-values.yaml" \
  >"$render_dir/seaweedfs.yaml"
grep -q 'claimName: se363-seaweedfs-data' "$seaweed_render"
grep -q 'mountPath: /data' "$seaweed_render"
if grep -q 'name: seaweedfs-sftp-secret' "$seaweed_render" \
  || grep -Eq 'BEGIN PRIVATE KEY|admin_password:' "$seaweed_render"; then
  echo "Rendered SeaweedFS contains an unexpected generated credential Secret." >&2
  exit 1
fi
if grep -Eq 'type: (NodePort|LoadBalancer)|nodePort:|hostPort:' "$seaweed_render"; then
  echo "Rendered SeaweedFS unexpectedly exposes a host/public port." >&2
  exit 1
fi
kubectl apply -f "$repo_root/infra/kubernetes/namespace.yaml"
kubectl apply -f "$repo_root/infra/kubernetes/storage/local-pv.yaml"
kubectl apply -f "$repo_root/infra/kubernetes/storage/local-pvc.yaml"
"$repo_root/infra/kubernetes/storage/create-s3-secret.sh"
"$helm_bin" upgrade --install seaweedfs "$patched_seaweed_chart" \
  --namespace se363-storage --wait --timeout 10m \
  -f "$repo_root/infra/kubernetes/storage/seaweedfs-values.yaml"

kubectl --namespace se363-storage rollout status deployment/seaweedfs-all-in-one --timeout=10m
kubectl --namespace se363-storage get pods,service,pvc -o wide
kubectl get pv se363-seaweedfs-pv

kubectl --namespace se363-storage delete job network-smoke --ignore-not-found --wait=true
kubectl apply -f "$repo_root/infra/kubernetes/acceptance/network-smoke.yaml"
kubectl --namespace se363-storage rollout status deployment/network-smoke-server --timeout=5m
kubectl --namespace se363-storage wait --for=condition=complete job/network-smoke --timeout=5m
kubectl --namespace se363-storage logs job/network-smoke

"$repo_root/infra/kubernetes/acceptance/verify-phase1.sh"
