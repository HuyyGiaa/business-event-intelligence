# Local Kubernetes and SeaweedFS

## Status

- Phase verdict: `PHASE_1_BLOCKED`
- Ubuntu gate: verified after the approved runtime replacement
- Kubernetes gate: deployed and verified on 2026-12-13 Asia/Ho_Chi_Minh
- SeaweedFS gate: deployed; authenticated persistence acceptance passed
- Final preservation gate: root-level post-deployment Bronze/Silver `_delta_log`
  audit pending
- Branch: `codex/phase1-kubernetes-seaweedfs`
- Baseline commit: `35aa725ceac1d38ca89ab305fc5f0063bcfd9762`

Kubernetes and storage live acceptance passed. Do not report the final Phase 1
acceptance verdict until the pending root-level Delta-log preservation audit passes.

## Verified pre-install baseline

Observed on 2026-12-13 Asia/Ho_Chi_Minh:

- Ubuntu 26.04.1 LTS (`resolute`), kernel `7.0.0-48-generic`.
- 30 GiB RAM, 18 GiB available; 8 GiB swap enabled and unused.
- Root ext4 filesystem: 334 GiB total, 77 GiB available.
- NetworkManager, systemd-resolved, AppArmor, host containerd, and Snap Docker active.
- UFW is configured with `ENABLED=no`; the bootstrap inspects it but does not enable,
  disable, or add firewall rules.
- cgroup v2 mounted at `/sys/fs/cgroup`.
- LAN/default route: `192.168.1.0/24`, host `192.168.1.14`.
- Docker bridge networks occupy `172.17.0.0/16` and `172.18.0.0/16` through
  `172.23.0.0/16`; no route overlaps `10.244.0.0/16` or `10.96.0.0/12`.
- Snap Docker reports 36 containers; the observed running count fluctuates between
  18 and 19 because one pre-existing container is in a restart loop. Its data root is
  `/var/snap/docker/common/var-lib-docker` and runtime socket is
  `/run/snap.docker/containerd/containerd.sock`.
- Before installation, Ubuntu containerd is 2.2.2 at
  `/run/containerd/containerd.sock`. The Ubuntu `docker.service` also references
  this host socket, but the existing 36-container workload is served by the
  separate Snap runtime. The approved bootstrap replacement removes the unused
  Ubuntu `docker.io`, `containerd`, and `runc` packages and installs the pinned
  Docker-repository `containerd.io` build. It snapshots Snap container, volume,
  network, runtime, and stable-container state and aborts if any of them changes.
- NVIDIA RTX 4060 is healthy with driver 595.112.07.
- `uv 0.13.14` and Helm `3.22.2` are installed under `~/.local/bin`; the Helm
  archive matched the publisher checksum.
- SE363 is clean at the recorded baseline before this branch's commits. E-Wallet is
  clean at `835ce2b3eebc5972ea66da0605025db19600b7da`.
- Two JSONL files contain 64 lines total (32 records represented in each historical
  source/result file). All five SE363 and all three E-Wallet volumes exist.
- Both Bronze and Silver volume inspections found three `_delta_log` directories.
- Baseline contract tests: 22 passed. With infrastructure tests: 36 passed.

The Ubuntu archive package is containerd 2.2.2, below the containerd 2.3 line
recommended for Kubernetes 1.37. The owner approved the exact replacement with
`containerd.io=2.3.6-1~ubuntu.26.04~resolute` from Docker's signed Ubuntu repository.
The downloaded `.deb` must match SHA-256
`0d51e79668678f0e92a116ae4092226ed24b1479d58760f1c3ac9c2880f28b28`.

## Pinned versions and sources

| Component | Version | Source |
|---|---:|---|
| Kubernetes | 1.37.4 | `https://pkgs.k8s.io/core:/stable:/v1.37/deb/` |
| containerd | 2.3.6 | Docker's signed Ubuntu 26.04 `resolute` repository |
| Calico | 3.33.1 | Official Tigera operator chart release |
| Helm | 3.22.2 | `https://get.helm.sh/` |
| SeaweedFS | 4.57 | Official `chrislusf/seaweedfs:4.57` image |
| SeaweedFS chart | 4.57.0 | Official SeaweedFS Helm repository |

Calico 3.33 explicitly tests Kubernetes 1.37. The downloaded Calico chart digest is
`cf1f816efc484fbe0a21a54718e92f0375dd8593ae97567a51730ac759f90828`;
the required `projectcalico.org.v3` CRD chart digest is
`9c85b80934e8759b75ceec4831925b379ca72e3946b7c659c0458b6c4b1ba478`;
the SeaweedFS chart digest is
`aefbe7191e2ec30cc2e5d2af45bcf18646dc96792e9ecd35c4c8d73e657fcbb1`.

## Installation

The Codex command sandbox has `no_new_privileges`, so the one privileged step must
run in the owner's native terminal. From the repository root, run:

```bash
sudo ./infra/kubernetes/bootstrap/install-host.sh && \
  ./infra/kubernetes/deploy-phase1.sh
```

The first script:

1. Repeats root-level Ubuntu, UFW, AppArmor, CRI, GPU, swap, and Docker checks.
   Before any repository or package change, it rejects `restarting` containers,
   requires two identical Docker state snapshots 30 seconds apart, and requires at
   least five minutes uptime for every running container.
2. Saves host configuration backups and logs under
   `~/.local/state/se363-phase1/`.
3. Adds Docker's and Kubernetes' signed repositories, downloads and checksums the
   exact `containerd.io` package, and simulates the runtime transaction.
4. Requires the removal set to equal exactly `containerd`, `docker.io`, and `runc`;
   any missing or additional removal aborts before installation. It then installs
   and holds `containerd.io` 2.3.6.
5. Separately simulates the Kubernetes package transaction with zero removals, then
   installs and holds kubelet/kubeadm/kubectl 1.37.4.
6. Configures kernel prerequisites, NetworkManager Calico exclusions, and host
   containerd systemd cgroups.
7. Verifies Snap Docker and required SE363/E-Wallet data did not change, then
   initializes kubeadm from the tracked
   configuration and writes the owner kubeconfig.

The second script, running unprivileged:

1. Verifies chart checksums, lints and renders both charts before installation.
2. Applies Calico's separately packaged 3.33.1 CRDs server-side, installs the
   operator, and waits for the node and CoreDNS.
3. Creates the retained local PV/PVC and an idempotent S3 authentication Secret.
4. Installs SeaweedFS, runs the bounded network Job, then performs the complete S3
   persistence acceptance test.

SeaweedFS chart 4.57.0 emits an unused SFTP credential hook whenever All-in-One is
enabled, even while SFTP is disabled. After verifying the official chart archive
checksum, the deployment script extracts a local copy and neutralizes only that
template. It then lints, fully renders, audits, and installs the same patched copy;
no SFTP Secret, endpoint, or credentials are created.

Neither script reboots, disables swap, changes a disk partition, resets a cluster,
purges packages, or deletes Docker resources. Removing the Ubuntu `docker.io` package
removes its host service/CLI but does not touch the separate Snap Docker service,
runtime, data root, containers, networks, or volumes. If any gate fails, stop and
inspect the persistent logs.

## Kubernetes configuration

- CRI socket: `/run/containerd/containerd.sock`.
- cgroup driver: systemd.
- Host swap: preserved; kubelet `failSwapOn: false`.
- Pod swap: `memorySwap.swapBehavior: NoSwap`.
- Pod CIDR: `10.244.0.0/16`.
- Calico routing: BGP disabled with VXLAN encapsulation; this is the supported
  operator combination for a local overlay without BGP peers.
- Service CIDR: `10.96.0.0/12`.
- API advertise address: `192.168.1.14:6443`; UFW remains unchanged. It is currently
  disabled, and any future firewall enablement requires a separately reviewed rule set.
- Consequently, TCP 6443 will be reachable from the local `192.168.1.0/24` LAN and is
  protected by Kubernetes TLS client authentication/RBAC, not by a host firewall. This
  LAN reachability is required by the pinned native kubeadm node address; it is not a
  NodePort/LoadBalancer or intentional public-Internet exposure. The owner must confirm
  that no router/NAT rule forwards public traffic to port 6443 before execution.
- Single control-plane node is registered without a scheduling taint.
- Reserved: 500m CPU/512 MiB each for Kubernetes and system services.

The kubeadm file is pinned to the current DHCP address and hostname. If either changes,
stop and update both kubeadm SAN/address fields or local-PV node affinity before use.

## SeaweedFS configuration

- Namespace: `se363-storage`.
- Release/service: `seaweedfs` / `seaweedfs-all-in-one`.
- S3 cluster endpoint: `http://seaweedfs-all-in-one.se363-storage.svc.cluster.local:8333`.
- Host access: `kubectl -n se363-storage port-forward --address 127.0.0.1 service/seaweedfs-all-in-one 8333:8333`.
- Bucket: `se363-lakehouse`.
- PVC/PV: `se363-seaweedfs-data` / `se363-seaweedfs-pv`, ReadWriteOnce.
- Host directory: `/var/lib/se363/seaweedfs`.
- Reclaim policy: `Retain`.
- Requests: 100m CPU, 256 MiB; limits: 1 CPU, 2 GiB.

The 30 GiB PV capacity is Kubernetes scheduling metadata. It is not a filesystem quota,
does not reserve 30 GiB, and does not prevent SeaweedFS from filling the root disk.

The live Secret `se363-seaweedfs-s3` contains an admin identity for local bucket
administration and a writer identity for future Pods. It is created once and reused.
Credentials are never printed or committed. Future workloads should reference the
Secret by key; they must not copy values into manifests.

## Operations

```bash
kubectl get nodes -o wide
kubectl get pods -A -o wide
kubectl -n se363-storage get deployment,service,pvc
kubectl get pv se363-seaweedfs-pv
kubectl -n se363-storage logs deployment/seaweedfs-all-in-one
kubectl -n se363-storage rollout restart deployment/seaweedfs-all-in-one
du -sh /var/lib/se363/seaweedfs
df -hT /
```

The rollout restart is safe when the PVC is bound. Do not uninstall the release, delete
the PVC/PV, change the retained host path, or modify the Secret without a reviewed data
and credential migration plan.

## Data safety and recovery

- A local PV survives container and Pod recreation, but not disk failure or loss of
  this single node.
- `Retain` prevents automatic PV deletion; it does not back up bytes.
- Back up `/var/lib/se363/seaweedfs` only from a consistent/quiesced state and protect
  the Kubernetes Secret separately. Never commit its decoded contents.
- The host-upgrade recovery bundle remains at
  `/home/huyy-giaa/Backups/se363-host-upgrade-2026-12-13`.
- Never run destructive cluster reset, PV/PVC deletion, host-path cleanup, Docker
  pruning, disk formatting, or partition changes without owner approval.

## Acceptance evidence

Live execution passed on 2026-12-13 Asia/Ho_Chi_Minh. The acceptance script recorded
and asserted:

- Node, Calico, CoreDNS, and all namespace Pod status.
- Successful bounded DNS and Pod-to-Service Job.
- Anonymous S3 PUT HTTP rejection status.
- Authenticated bucket/object listing.
- Original, pre-recreation, and post-recreation SHA-256 values.
- Old and new SeaweedFS Pod UIDs and rollout status.
- PV/PVC binding, resource requests/limits, root disk and data-directory usage.
- Docker daemon, network, and volume inventories after CNI installation.

The S3 client is pinned to `awscli==1.46.3` through `uvx`. Anonymous rejection must
return HTTP 403; a generic non-2xx or server error is not accepted as proof of auth.

The script may emit `K8S_SINGLE_NODE_READY`, `SEAWEEDFS_OBJECT_STORAGE_READY`, and
`LIVE_K8S_STORAGE_ACCEPTANCE_PASSED`. It deliberately does **not** emit the final
Phase 1 verdict. `PHASE_1_KUBERNETES_SEAWEEDFS_ACCEPTED` is reserved for the separate
post-deployment preservation audit of Docker/E-Wallet Git state, JSONL evidence,
Bronze/Silver Delta logs, and host networking.

Persistent logs are under `~/.local/state/se363-phase1/`. Credential values are not
written to those logs.

Observed live results:

- Node `huyy-giaa-system-product-name` Ready on Kubernetes 1.37.4 and
  containerd 2.3.6.
- Calico, IP pools, CoreDNS, and the bounded network smoke workload healthy.
- SeaweedFS chart/image 4.57.0/4.57 deployed with the retained 30 GiB local PV/PVC
  bound at `/var/lib/se363/seaweedfs`.
- Anonymous PUT returned HTTP 403. Authenticated PUT/LIST/GET succeeded.
- Original, pre-recreation, and post-recreation SHA-256 were all
  `f3688ab99533fa24a32fca75c4080171518a53a41c7c5771cfbf2ef862f236f7`.
- Docker container, volume, and network inventories matched their pre-install
  snapshots; historical JSONL checksums and required SE363/E-Wallet volumes remained
  present.
- Pending: record the post-deployment `_delta_log` directory counts inside the
  root-owned Bronze and Silver Snap Docker volume paths.

## Limitations

- Single-node control plane, storage, and application runtime are not highly available.
- The local PV is tied to one hostname and one root filesystem.
- The API advertise address is tied to the current LAN address.
- No metrics-server is installed; Kubernetes resource requests/limits and host process
  metrics are used instead of `kubectl top`.
- SeaweedFS is not yet accepted for Delta Lake transaction semantics. Phase 2 must run
  separate S3A/Delta create, read, MERGE, replay, and restart tests before any migration.

## Next gate

After the final preservation gate passes, the next task is Phase 2 Spark + Delta Lake
integration with SeaweedFS. This runbook does not implement it.
