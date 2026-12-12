# Native Kubernetes and SeaweedFS Design

## Intent

Implement Master Plan Section 30 gates K1 and K2 on the upgraded Ubuntu 26.04.1
workstation: a reproducible native single-node Kubernetes cluster and authenticated,
persistent SeaweedFS S3 object storage. The result is a local development/demo
foundation for later Spark/Delta work, without deploying later phases.

## Goals

- Accept the Ubuntu upgrade only after host, runtime, network, GPU, repository, and
  dataset checks pass.
- Install kubeadm/kubelet/kubectl 1.37.4 and Helm 3.22.2 from official sources.
- Run Kubernetes against the host `/run/containerd/containerd.sock` with systemd
  cgroups, while preserving Snap Docker's separate runtime and existing workloads.
- Keep the 8 GiB host swap enabled while Kubernetes workloads use `NoSwap`.
- Install Calico 3.33.1 with non-overlapping Pod CIDR `10.244.0.0/16` and Service
  CIDR `10.96.0.0/12`.
- Deploy SeaweedFS 4.57 through chart 4.57.0 in namespace `se363-storage`.
- Persist the complete All-in-One `/data` directory at `/var/lib/se363/seaweedfs`
  through a 30 GiB static local PV with `Retain` policy.
- Prove authenticated S3 put/list/get, anonymous-write rejection, matching hashes,
  and persistence after Pod recreation.
- Commit reproducible manifests and a complete operations/evidence runbook locally.

## Non-goals and anti-goals

- No Spark/Delta S3A integration, crawler deployment, Redpanda, PostgreSQL, NLP,
  Gold, Agents, or other later-phase services.
- No Snap Docker replacement, volume/image/network deletion, disk formatting,
  partition changes, Kubernetes reset, host reboot, Git push, or merge. The owner
  separately approved removing the unused Ubuntu `docker.io`, `containerd`, and
  `runc` packages in the exact transaction that installs containerd.io 2.3.6.
- No public NodePort/LoadBalancer, committed credentials, kubeconfig, or private keys.
- No broad disabling of UFW, AppArmor, or NetworkManager.

## Constraints

- Ubuntu 26.04.1, kernel 7.0.0-48, roughly 30 GiB RAM and 77 GiB free disk.
- The live Snap Docker runtime is `/run/snap.docker/containerd/containerd.sock`; the
  Kubernetes runtime is containerd.io 2.3.6 at `/run/containerd/containerd.sock`.
- LAN `192.168.1.0/24` and Docker `172.17.0.0/16` through `172.23.0.0/16` must not
  overlap the Kubernetes CIDRs.
- Static local PV capacity is scheduling metadata, not a physical quota or reserved
  allocation. Real free-space monitoring remains mandatory.
- The owner controls all reboots and destructive actions.

## Approaches considered

### Container runtime

1. Replace Ubuntu containerd 2.2.2 with Docker's signed, checksum-pinned
   containerd.io 2.3.6 package. Initially deferred, then selected after Kubernetes
   1.37 compatibility review and explicit owner approval of the exact removal set.
2. Reuse Ubuntu containerd 2.2.2. Rejected after compatibility review. Snap Docker
   remains isolated on its own containerd socket and is gated by before/after checks.

### Calico installation

1. Vendor the large raw manifest. This is explicit but hard to review and update.
2. Install the official Tigera Operator Helm chart pinned to 3.33.1 and keep the small
   values file in Git. Chosen for pinned, renderable, lifecycle-managed configuration.

### SeaweedFS storage

1. Use the chart's default `emptyDir`. Rejected because it loses data on Pod recreation.
2. Let the chart create a generic PVC. Rejected because there is no default local
   provisioner and it obscures host-path ownership.
3. Bind a static retained local PV/PVC and configure All-in-One `existingClaim`. Chosen
   because the chart mounts that claim as the whole `/data` tree, covering master,
   volume, filer metadata, and object data.

## Design

Versioned repository files describe containerd, kubeadm/kubelet, NetworkManager,
Calico, namespace, local PV/PVC, SeaweedFS values, secret generation, and acceptance
workloads. Host bootstrap copies only the reviewed configurations, adds official pinned
repositories/binaries, initializes kubeadm once, and removes only the control-plane
scheduling taint.

The SeaweedFS chart runs one All-in-One Pod with conservative resources and a
ClusterIP service. S3 credentials are generated once into an existing Kubernetes
Secret and never written to tracked files. Host access uses a port-forward bound to
`127.0.0.1:8333`; cluster clients use the service DNS name.

Acceptance uses a tiny network Job plus an S3 JSONL object. The object is hashed,
uploaded, listed, downloaded and compared, then the SeaweedFS Pod is deleted and
recreated against the retained claim before a second download/hash comparison. Existing
Docker projects, volumes, networks, Git repositories, and JSONL/Delta evidence are
rechecked afterward.

