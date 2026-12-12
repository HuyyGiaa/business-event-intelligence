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
install -d -m 0750 -o "$owner" -g "$owner" "$state_dir" "$backup_dir"
log_file="$state_dir/host-install.log"
touch "$log_file"
chown "$owner:$owner" "$log_file"
exec > >(tee -a "$log_file") 2>&1

echo "== SE363 native Kubernetes host bootstrap =="
date --iso-8601=seconds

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

if ip -4 route show table all | awk '$1 ~ /^10\.(244|96)\./ {found=1} END {exit !found}'; then
  echo "A route already overlaps the planned Pod or Service CIDR." >&2
  exit 1
fi

dpkg --audit
apt-get check
systemctl is-active NetworkManager systemd-resolved apparmor containerd snap.docker.dockerd.service
ufw status verbose
aa-status
swapon --show
stat -fc %T /sys/fs/cgroup
df -hT /
free -h
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader

docker ps --format '{{.ID}} {{.Names}} {{.Status}}' | sort >"$state_dir/snap-docker-before.txt"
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

docker ps --format '{{.ID}} {{.Names}} {{.Status}}' | sort >"$state_dir/snap-docker-after-containerd.txt"
if ! cmp -s "$state_dir/snap-docker-before.txt" "$state_dir/snap-docker-after-containerd.txt"; then
  echo "Snap Docker container state changed after host containerd restart; stopping." >&2
  diff -u "$state_dir/snap-docker-before.txt" "$state_dir/snap-docker-after-containerd.txt" || true
  exit 1
fi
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
