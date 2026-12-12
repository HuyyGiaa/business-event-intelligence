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

docker_root="$(docker info --format '{{.DockerRootDir}}')"
docker_runtime="$(docker info --format '{{.Containerd.Address}}')"
if [ "$docker_root" != /var/snap/docker/common/var-lib-docker ] \
  || [ "$docker_runtime" != /run/snap.docker/containerd/containerd.sock ]; then
  echo "Docker CLI is not targeting the expected Snap Docker runtime; refusing." >&2
  exit 1
fi
docker ps -a --no-trunc --format '{{.ID}} {{.Names}}' \
  | sort >"$state_dir/snap-docker-inventory-before.txt"
docker ps --filter status=running --no-trunc --format '{{.ID}}' \
  | sort | while IFS= read -r container_id; do
      docker inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$container_id"
    done >"$state_dir/snap-docker-running-baseline.txt"
{
  printf 'dockerd_main_pid='
  systemctl show --property=MainPID --value snap.docker.dockerd.service
  pgrep -a -x containerd | awk '/\/run\/snap\.docker\/containerd\/containerd\.toml/'
} >"$state_dir/snap-docker-runtime-before.txt"
docker info --format 'Root={{.DockerRootDir}} Containerd={{.Containerd.Address}} Containers={{.Containers}} Running={{.ContainersRunning}}'
ps -eo pid,user,cmd | grep -E '[c]ontainerd|[d]ockerd'
ss -lxnp | grep -E 'containerd|docker' || true
ctr plugins ls | awk '$1 == "io.containerd.grpc.v1" && $2 == "cri" && $4 == "ok" {found=1} END {exit !found}'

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

install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.37/deb/Release.key \
  | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes-apt-keyring.gpg
chmod 0644 /etc/apt/keyrings/kubernetes-apt-keyring.gpg
printf '%s\n' 'deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] https://pkgs.k8s.io/core:/stable:/v1.37/deb/ /' \
  | install -m 0644 /dev/stdin /etc/apt/sources.list.d/kubernetes.list

apt-get update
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

docker ps -a --no-trunc --format '{{.ID}} {{.Names}}' \
  | sort >"$state_dir/snap-docker-inventory-after-containerd.txt"
{
  printf 'dockerd_main_pid='
  systemctl show --property=MainPID --value snap.docker.dockerd.service
  pgrep -a -x containerd | awk '/\/run\/snap\.docker\/containerd\/containerd\.toml/'
} >"$state_dir/snap-docker-runtime-after-containerd.txt"
if ! cmp -s "$state_dir/snap-docker-inventory-before.txt" \
  "$state_dir/snap-docker-inventory-after-containerd.txt"; then
  echo "Snap Docker container inventory changed after host containerd restart; stopping." >&2
  diff -u "$state_dir/snap-docker-inventory-before.txt" \
    "$state_dir/snap-docker-inventory-after-containerd.txt" || true
  exit 1
fi
if ! cmp -s "$state_dir/snap-docker-runtime-before.txt" \
  "$state_dir/snap-docker-runtime-after-containerd.txt"; then
  echo "Snap Docker daemon/runtime identity changed after host containerd restart; stopping." >&2
  diff -u "$state_dir/snap-docker-runtime-before.txt" \
    "$state_dir/snap-docker-runtime-after-containerd.txt" || true
  exit 1
fi
verify_snap_running_baseline() {
  while IFS=' ' read -r container_id started_at restart_count; do
    [ -n "$container_id" ] || continue
    current="$(docker inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$container_id")"
    if [ "$current" != "$container_id $started_at $restart_count" ]; then
      echo "A baseline Snap Docker container restarted or stopped: $container_id" >&2
      return 1
    fi
  done <"$state_dir/snap-docker-running-baseline.txt"
}
verify_snap_running_baseline
systemctl is-active snap.docker.dockerd.service
systemctl is-active docker.service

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
docker info >/dev/null
systemctl is-active snap.docker.dockerd.service

printf '%s\n' 'HOST_BOOTSTRAP_COMPLETE' >"$state_dir/host-status"
chown -R "$owner:$owner" "$state_dir"
echo "HOST_BOOTSTRAP_COMPLETE"
