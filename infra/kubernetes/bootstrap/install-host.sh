#!/usr/bin/env bash
# Install and initialize the native Kubernetes host without rebooting or altering Snap Docker.
set -Eeuo pipefail

if [ "${EUID}" -ne 0 ]; then
  echo "Run this script through sudo from the repository root." >&2
  exit 1
fi

owner="${SUDO_USER:-}"
if [ -z "$owner" ] || [ "$owner" = root ]; then
  echo "SUDO_USER must identify the desktop owner." >&2
  exit 1
fi

owner_home="$(getent passwd "$owner" | cut -d: -f6)"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)"
state_dir="$owner_home/.local/state/se363-phase1"
backup_dir="$state_dir/host-backup-$(date +%Y%m%dT%H%M%S)"
log_file="$state_dir/host-install.log"
snap_docker=/snap/docker/current/bin/docker
runtime_package='containerd.io=2.3.6-1~ubuntu.26.04~resolute'
runtime_sha256=0d51e79668678f0e92a116ae4092226ed24b1479d58760f1c3ac9c2880f28b28
runtime_deb_name=containerd.io_2.3.6-1~ubuntu.26.04~resolute_amd64.deb

. /etc/os-release
if [ "${VERSION_CODENAME:-}" != resolute ]; then
  echo "Expected Ubuntu resolute; found ${VERSION_CODENAME:-unknown}." >&2
  exit 1
fi

if [ "$(hostname)" != "huyy-giaa-System-Product-Name" ]; then
  echo "OS hostname differs from the host identity pinned for this bootstrap." >&2
  exit 1
fi

node_ip="$(ip -4 route get 1.1.1.1 | awk '{for (i=1; i<=NF; i++) if ($i=="src") {print $(i+1); exit}}')"
if [ "$node_ip" != "192.168.1.14" ]; then
  echo "Node IP is $node_ip, but kubeadm-config.yaml is pinned to 192.168.1.14." >&2
  exit 1
fi

python3 - <<'PY'
import ipaddress
import json
import subprocess

planned = (
    ipaddress.ip_network("10.244.0.0/16"),
    ipaddress.ip_network("10.96.0.0/12"),
)
routes = json.loads(
    subprocess.check_output(["ip", "-j", "-4", "route", "show", "table", "all"])
)
conflicts = []
for route in routes:
    destination = route.get("dst")
    if not destination or destination == "default":
        continue
    network = ipaddress.ip_network(destination, strict=False)
    if any(network.overlaps(candidate) for candidate in planned):
        conflicts.append(destination)
if conflicts:
    raise SystemExit(
        "Routes overlap the planned Pod or Service CIDR: " + ", ".join(conflicts)
    )
PY

cluster_markers=(
  /etc/kubernetes/admin.conf
  /var/lib/kubelet/config.yaml
  /etc/kubernetes/kubelet.conf
  /etc/kubernetes/controller-manager.conf
  /etc/kubernetes/scheduler.conf
)
for marker in "${cluster_markers[@]}"; do
  if [ -e "$marker" ]; then
    echo "Existing Kubernetes state found at $marker; refusing host mutation." >&2
    exit 1
  fi
done
for directory in /etc/kubernetes/manifests /etc/kubernetes/pki /var/lib/etcd; do
  if [ -d "$directory" ] && find "$directory" -mindepth 1 -print -quit | grep -q .; then
    echo "Existing Kubernetes state found under $directory; refusing host mutation." >&2
    exit 1
  fi
done

install -d -m 0750 -o "$owner" -g "$owner" "$state_dir" "$backup_dir"
touch "$log_file"
chown "$owner:$owner" "$log_file"
exec > >(tee -a "$log_file") 2>&1

echo "== SE363 native Kubernetes host bootstrap =="
date --iso-8601=seconds

dpkg --audit
apt-get check
systemctl is-active NetworkManager systemd-resolved apparmor containerd snap.docker.dockerd.service
systemctl is-active docker.service
ufw status verbose
aa-status
swapon --show
stat -fc %T /sys/fs/cgroup
df -hT /
free -h
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader

if [ ! -x "$snap_docker" ]; then
  echo "Expected Snap Docker CLI at $snap_docker." >&2
  exit 1
fi
docker_root="$("$snap_docker" info --format '{{.DockerRootDir}}')"
docker_runtime="$("$snap_docker" info --format '{{.Containerd.Address}}')"
if [ "$docker_root" != /var/snap/docker/common/var-lib-docker ] \
  || [ "$docker_runtime" != /run/snap.docker/containerd/containerd.sock ]; then
  echo "Docker CLI is not targeting the expected Snap Docker runtime; refusing." >&2
  exit 1
fi
snapshot_snap_container_state() {
  local destination="$1"
  "$snap_docker" ps -aq --no-trunc | sort | while IFS= read -r container_id; do
    [ -n "$container_id" ] || continue
    "$snap_docker" inspect --format \
      '{{.Id}} {{.State.Status}} {{.State.StartedAt}} {{.RestartCount}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
      "$container_id"
  done >"$destination"
}
preflight_state_1="$state_dir/snap-docker-state-preflight-1.txt"
preflight_state_2="$state_dir/snap-docker-state-preflight-2.txt"
snapshot_snap_container_state "$preflight_state_1"
if awk '$2 == "restarting" {print; found=1} END {exit !found}' "$preflight_state_1"; then
  echo "Snap Docker has a restarting container; stabilize it before host mutation." >&2
  exit 1
fi
sleep 30
snapshot_snap_container_state "$preflight_state_2"
if ! cmp -s "$preflight_state_1" "$preflight_state_2"; then
  echo "Snap Docker container state changed during the 30-second preflight window." >&2
  diff -u "$preflight_state_1" "$preflight_state_2" || true
  exit 1
fi
now_epoch="$(date +%s)"
while IFS=' ' read -r container_id status started_at _restart_count _health; do
  [ "$status" = running ] || continue
  started_epoch="$(date --date "$started_at" +%s)"
  if [ "$((now_epoch - started_epoch))" -lt 300 ]; then
    echo "Running Snap Docker container has less than five minutes uptime: $container_id" >&2
    exit 1
  fi
done <"$preflight_state_2"
"$snap_docker" ps -a --no-trunc --format '{{.ID}} {{.Names}}' \
  | sort >"$state_dir/snap-docker-inventory-before.txt"
"$snap_docker" ps --filter status=running --no-trunc --format '{{.ID}}' \
  | sort | while IFS= read -r container_id; do
      "$snap_docker" inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$container_id"
    done >"$state_dir/snap-docker-running-baseline.txt"
"$snap_docker" volume ls --format '{{.Name}}' \
  | sort >"$state_dir/snap-docker-volumes-before.txt"
"$snap_docker" network ls --no-trunc --format '{{.ID}} {{.Name}} {{.Driver}} {{.Scope}}' \
  | sort >"$state_dir/snap-docker-networks-before.txt"
find "$repo_root/data" -type f -name '*.jsonl' -print0 \
  | sort -z | xargs -0 --no-run-if-empty sha256sum \
  >"$state_dir/se363-jsonl-before.sha256"
{
  printf 'dockerd_main_pid='
  systemctl show --property=MainPID --value snap.docker.dockerd.service
  pgrep -a -x containerd | awk '/\/run\/snap\.docker\/containerd\/containerd\.toml/'
} >"$state_dir/snap-docker-runtime-before.txt"
"$snap_docker" info --format 'Root={{.DockerRootDir}} Containerd={{.Containerd.Address}} Containers={{.Containers}} Running={{.ContainersRunning}}'
verify_snap_running_baseline() {
  while IFS=' ' read -r container_id started_at restart_count; do
    [ -n "$container_id" ] || continue
    current="$("$snap_docker" inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$container_id")"
    if [ "$current" != "$container_id $started_at $restart_count" ]; then
      echo "A baseline Snap Docker container restarted or stopped: $container_id" >&2
      return 1
    fi
  done <"$state_dir/snap-docker-running-baseline.txt"
}
verify_required_data_volumes() {
  local volume mountpoint
  local required_volumes=(
    ewallet-data-ai-platform_minio-data
    ewallet-data-ai-platform_postgres-data
    ewallet-data-ai-platform_redpanda-data
    se363-p12b-pilot_bronze-data
    se363-p12b-pilot_checkpoint-data
    se363-p12b-pilot_processing-state
    se363-p12b-pilot_redpanda-data
    se363-p12b-pilot_silver-data
  )
  for volume in "${required_volumes[@]}"; do
    mountpoint="$("$snap_docker" volume inspect --format '{{.Mountpoint}}' "$volume")"
    if [ ! -d "$mountpoint" ] || ! find "$mountpoint" -mindepth 1 -print -quit | grep -q .; then
      echo "Required Docker data volume is absent or empty: $volume" >&2
      return 1
    fi
  done
}
verify_snap_snapshot() {
  local label="$1"
  "$snap_docker" ps -a --no-trunc --format '{{.ID}} {{.Names}}' \
    | sort >"$state_dir/snap-docker-inventory-$label.txt"
  "$snap_docker" volume ls --format '{{.Name}}' \
    | sort >"$state_dir/snap-docker-volumes-$label.txt"
  "$snap_docker" network ls --no-trunc --format '{{.ID}} {{.Name}} {{.Driver}} {{.Scope}}' \
    | sort >"$state_dir/snap-docker-networks-$label.txt"
  {
    printf 'dockerd_main_pid='
    systemctl show --property=MainPID --value snap.docker.dockerd.service
    pgrep -a -x containerd | awk '/\/run\/snap\.docker\/containerd\/containerd\.toml/'
  } >"$state_dir/snap-docker-runtime-$label.txt"
  for subject in inventory volumes networks runtime; do
    if ! cmp -s "$state_dir/snap-docker-$subject-before.txt" \
      "$state_dir/snap-docker-$subject-$label.txt"; then
      echo "Snap Docker $subject changed during $label; stopping." >&2
      diff -u "$state_dir/snap-docker-$subject-before.txt" \
        "$state_dir/snap-docker-$subject-$label.txt" || true
      return 1
    fi
  done
  verify_snap_running_baseline
  verify_required_data_volumes
  find "$repo_root/data" -type f -name '*.jsonl' -print0 \
    | sort -z | xargs -0 --no-run-if-empty sha256sum \
    >"$state_dir/se363-jsonl-$label.sha256"
  if ! cmp -s "$state_dir/se363-jsonl-before.sha256" \
    "$state_dir/se363-jsonl-$label.sha256"; then
    echo "SE363 historical JSONL changed during $label; stopping." >&2
    return 1
  fi
}
verify_required_data_volumes
ps -eo pid,user,cmd | grep -E '[c]ontainerd|[d]ockerd'
ss -lxnp | grep -E 'containerd|docker' || true
ctr plugins ls | awk '$1 == "io.containerd.grpc.v1" && $2 == "cri" && $4 == "ok" {found=1} END {exit !found}'
if ! host_containerd_namespace_output="$(ctr namespaces list --quiet)"; then
  echo "Could not enumerate Ubuntu host containerd namespaces; refusing replacement." >&2
  exit 1
fi
mapfile -t host_containerd_namespaces < <(printf '%s' "$host_containerd_namespace_output")
for namespace in "${host_containerd_namespaces[@]}"; do
  if ! namespace_containers="$(ctr --namespace "$namespace" containers list --quiet)" \
    || ! namespace_tasks="$(ctr --namespace "$namespace" tasks list --quiet)"; then
    echo "Could not enumerate Ubuntu host containerd namespace $namespace; refusing replacement." >&2
    exit 1
  fi
  if [ -n "$namespace_containers" ] || [ -n "$namespace_tasks" ]; then
    echo "Ubuntu host containerd namespace $namespace has workloads; refusing replacement." >&2
    exit 1
  fi
done

for package in docker.io containerd runc; do
  if [ "$(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true)" != 'install ok installed' ]; then
    echo "Expected pre-transaction package $package is not installed; refusing a different transaction." >&2
    exit 1
  fi
done
if dpkg-query -W -f='${Status}' containerd.io 2>/dev/null | grep -q 'install ok installed'; then
  echo "containerd.io is already installed; refusing a partial or repeated transaction." >&2
  exit 1
fi

if [ -e /etc/containerd/config.toml ]; then
  cp -a /etc/containerd/config.toml "$backup_dir/containerd-config.toml"
else
  touch "$backup_dir/containerd-config.was-absent"
fi
if [ -e /etc/NetworkManager/conf.d/calico.conf ]; then
  cp -a /etc/NetworkManager/conf.d/calico.conf "$backup_dir/NetworkManager-calico.conf"
else
  touch "$backup_dir/NetworkManager-calico.was-absent"
fi
for path in /etc/apt/keyrings/docker.asc /etc/apt/sources.list.d/docker.list; do
  if [ -e "$path" ]; then
    cp -a "$path" "$backup_dir/$(basename "$path")"
  else
    touch "$backup_dir/$(basename "$path").was-absent"
  fi
done

install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | install -m 0644 /dev/stdin /etc/apt/keyrings/docker.asc
printf '%s\n' 'deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu resolute stable' \
  | install -m 0644 /dev/stdin /etc/apt/sources.list.d/docker.list
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.37/deb/Release.key \
  | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes-apt-keyring.gpg
chmod 0644 /etc/apt/keyrings/kubernetes-apt-keyring.gpg
printf '%s\n' 'deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] https://pkgs.k8s.io/core:/stable:/v1.37/deb/ /' \
  | install -m 0644 /dev/stdin /etc/apt/sources.list.d/kubernetes.list

apt-get update
download_dir="$state_dir/packages"
install -d -m 0750 -o "$owner" -g "$owner" "$download_dir"
(
  cd "$download_dir"
  apt-get download "$runtime_package"
)
runtime_deb="$download_dir/$runtime_deb_name"
printf '%s  %s\n' "$runtime_sha256" "$runtime_deb" | sha256sum -c -
runtime_simulation="$state_dir/apt-containerd-2.3.6-simulation.txt"
apt-get --simulate install "$runtime_deb" | tee "$runtime_simulation"
approved_removals=(containerd docker.io runc)
if ! diff -u \
  <(printf '%s\n' "${approved_removals[@]}" | sort) \
  <(awk '$1 == "Remv" {print $2}' "$runtime_simulation" | sort -u); then
  echo "Runtime transaction removals differ from the exact owner-approved allowlist." >&2
  exit 1
fi
approved_installs=(containerd.io)
if ! diff -u \
  <(printf '%s\n' "${approved_installs[@]}" | sort) \
  <(awk '$1 == "Inst" {print $2}' "$runtime_simulation" | sort -u); then
  echo "Runtime transaction installs differ from the exact owner-approved package." >&2
  exit 1
fi
apt-get install -y "$runtime_deb"
apt-mark hold containerd.io
if [ "$(dpkg-query -W -f='${Version}' containerd.io)" != '2.3.6-1~ubuntu.26.04~resolute' ]; then
  echo "Installed containerd.io version is not the pinned 2.3.6 build." >&2
  exit 1
fi
containerd --version | grep -Eq ' v?2\.3\.6([[:space:]]|$)'
systemctl is-active containerd snap.docker.dockerd.service
verify_snap_snapshot after-runtime-replacement

packages=(
  conntrack
  cri-tools
  kubeadm=1.37.4-1.1
  kubectl=1.37.4-1.1
  kubelet=1.37.4-1.1
  kubernetes-cni
  socat
)
simulation="$state_dir/apt-kubernetes-simulation.txt"
apt-get --simulate install "${packages[@]}" | tee "$simulation"
if grep -q '^Remv ' "$simulation"; then
  echo "APT simulation proposed removals; refusing installation." >&2
  exit 1
fi
apt-get install -y "${packages[@]}"
apt-mark hold kubelet kubeadm kubectl

printf '%s\n' overlay br_netfilter | install -m 0644 /dev/stdin /etc/modules-load.d/k8s.conf
modprobe overlay
modprobe br_netfilter
printf '%s\n' \
  'net.bridge.bridge-nf-call-iptables = 1' \
  'net.bridge.bridge-nf-call-ip6tables = 1' \
  'net.ipv4.ip_forward = 1' \
  | install -m 0644 /dev/stdin /etc/sysctl.d/99-kubernetes-cri.conf
sysctl --system

install -m 0644 "$repo_root/infra/kubernetes/bootstrap/NetworkManager-calico.conf" \
  /etc/NetworkManager/conf.d/calico.conf
nmcli general reload

install -m 0644 "$repo_root/infra/kubernetes/bootstrap/containerd-config.toml" \
  /etc/containerd/config.toml
containerd --config /etc/containerd/config.toml config dump >/dev/null
systemctl restart containerd
systemctl is-active containerd
ctr plugins ls | awk '$1 == "io.containerd.grpc.v1" && $2 == "cri" && $4 == "ok" {found=1} END {exit !found}'
containerd --config /etc/containerd/config.toml config dump | grep 'SystemdCgroup = true'

verify_snap_snapshot after-containerd
systemctl is-active snap.docker.dockerd.service

install -d -m 0750 /var/lib/se363/seaweedfs
chown root:root /var/lib/se363/seaweedfs

kubeadm config validate --config "$repo_root/infra/kubernetes/bootstrap/kubeadm-config.yaml"
kubeadm config images pull --config "$repo_root/infra/kubernetes/bootstrap/kubeadm-config.yaml"
if [ -e /etc/kubernetes/admin.conf ]; then
  echo "Existing /etc/kubernetes/admin.conf found; refusing to initialize a second cluster." >&2
  exit 1
fi
kubeadm init --config "$repo_root/infra/kubernetes/bootstrap/kubeadm-config.yaml"
verify_snap_running_baseline

owner_kube_dir="$owner_home/.kube"
install -d -m 0700 -o "$owner" -g "$owner" "$owner_kube_dir"
if [ -e "$owner_kube_dir/config" ]; then
  cp -a "$owner_kube_dir/config" "$backup_dir/user-kubeconfig"
fi
install -m 0600 -o "$owner" -g "$owner" /etc/kubernetes/admin.conf "$owner_kube_dir/config"
systemctl enable kubelet

kubectl --kubeconfig /etc/kubernetes/admin.conf get nodes -o wide
"$snap_docker" info >/dev/null
systemctl is-active snap.docker.dockerd.service

printf '%s\n' 'HOST_BOOTSTRAP_COMPLETE' >"$state_dir/host-status"
chown -R "$owner:$owner" "$state_dir"
echo "HOST_BOOTSTRAP_COMPLETE"
