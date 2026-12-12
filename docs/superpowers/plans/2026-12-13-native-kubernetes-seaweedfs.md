# Native Kubernetes and SeaweedFS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and accept a native single-node Kubernetes 1.37.4 cluster with persistent authenticated SeaweedFS 4.57 S3 storage on Ubuntu 26.04.1.

**Architecture:** Replace the unused Ubuntu container runtime packages through the owner-approved exact transaction with checksum-pinned containerd.io 2.3.6, configure CRI v1 and systemd cgroups, bootstrap kubeadm with host swap preserved and Pod swap disabled, and install Calico 3.33.1 from its pinned operator chart. Bind SeaweedFS All-in-One's complete `/data` directory to a retained static local PV and expose S3 only through a ClusterIP plus localhost port-forward.

**Tech Stack:** Ubuntu 26.04.1, containerd.io 2.3.6, Kubernetes 1.37.4, Calico 3.33.1, Helm 3.22.2, SeaweedFS/chart 4.57/4.57.0, Bash, Kubernetes YAML, Python unittest

**Spec:** `docs/superpowers/specs/2026-12-13-native-kubernetes-seaweedfs-design.md`

## Global Constraints

- Do not remove Snap Docker or unrelated packages, or delete containers, images, networks, volumes, datasets, or Git history. Only the exact owner-approved removal of Ubuntu `docker.io`, `containerd`, and `runc` is allowed.
- Do not format/repartition disks, reset Kubernetes, reboot, push, merge, or broadly disable UFW/AppArmor.
- Do not commit credentials, kubeconfig, private keys, or generated local evidence containing secrets.
- Preserve the 8 GiB host swap; kubelet must use `failSwapOn: false` and `memorySwap.swapBehavior: NoSwap`.
- Pod CIDR is `10.244.0.0/16`; Service CIDR is `10.96.0.0/12` unless a newly observed route conflicts.
- Stop after Phase 1; do not implement Spark/Delta integration or later application phases.

## Review Focus

- A second Docker daemon shares host containerd: restarting host containerd must not interrupt the 18 Snap Docker containers.
- NetworkManager/UFW rules must allow Calico and Pod egress without exposing the API or breaking Docker bridges.
- The rendered chart must mount the existing PVC at the All-in-One `/data`, not an `emptyDir`.
- Secret generation must be idempotent and must never print or commit credential values.
- Persistence evidence must recreate the SeaweedFS Pod, not merely restart its process.

---

### Task 1: Host and data acceptance gate

**Files:**
- Create: `docs/infra/local-kubernetes-seaweedfs.md`

**Interfaces:**
- Consumes: upgrade handoff, recovery inventory, repository and Docker baselines
- Produces: recorded `UBUNTU_UPGRADE_ACCEPTED` evidence and exact runtime/network decisions

- [ ] Run package, service, DNS, UFW, AppArmor, cgroup, swap, GPU, Docker socket, route, Git, JSONL, volume, and Delta-log checks; record exact results.
- [ ] Restore `uv` through Astral's supported user-level installer if absent; verify without touching project lockfiles.
- [ ] Confirm host containerd CRI v1 and Snap Docker isolation with root-level socket/namespace checks.
- [ ] Add the verified baseline and decisions to the runbook.
- [ ] Verify the existing Python test suite remains green and commit the gate evidence.

### Task 2: Reproducible cluster and storage configuration

**Files:**
- Create: `tests/infra/test_local_kubernetes.py`
- Create: `infra/kubernetes/README.md`
- Create: `infra/kubernetes/bootstrap/containerd-config.toml`
- Create: `infra/kubernetes/bootstrap/kubeadm-config.yaml`
- Create: `infra/kubernetes/bootstrap/NetworkManager-calico.conf`
- Create: `infra/kubernetes/calico/values.yaml`
- Create: `infra/kubernetes/namespace.yaml`
- Create: `infra/kubernetes/storage/local-pv.yaml`
- Create: `infra/kubernetes/storage/local-pvc.yaml`
- Create: `infra/kubernetes/storage/seaweedfs-values.yaml`
- Create: `infra/kubernetes/storage/create-s3-secret.sh`
- Create: `infra/kubernetes/acceptance/network-smoke.yaml`

**Interfaces:**
- Consumes: Task 1 runtime socket, hostname, CIDRs, versions, and storage path
- Produces: pinned, testable bootstrap/Calico/storage configuration and secret interface `se363-seaweedfs-s3`

- [ ] Write failing unittest assertions for pinned versions, CIDRs, swap behavior, CRI socket, systemd cgroups, retained local PV, whole-data existing claim, ClusterIP-only S3, resource bounds, and absence of credentials.
- [ ] Run `python3 -m unittest tests.infra.test_local_kubernetes -v`; expect failures because configuration is absent.
- [ ] Add the minimal configuration and idempotent secret-creation script needed to satisfy the tests.
- [ ] Re-run the infra tests and the full repository unittest suite; expect PASS.
- [ ] Run shell syntax checks and `git diff --check`; commit the reproducible configuration.

### Task 3: Native Kubernetes installation and acceptance

**Files:**
- Modify: `docs/infra/local-kubernetes-seaweedfs.md`

**Interfaces:**
- Consumes: Task 2 containerd, kubeadm, NetworkManager, and Calico configuration
- Produces: healthy node, CoreDNS/Calico, internal DNS/Service/Job evidence, and verdict `K8S_SINGLE_NODE_READY`

- [ ] Back up the absent/existing host configurations and simulate every APT transaction; stop on critical removals.
- [ ] Install kubelet/kubeadm/kubectl `1.37.4-1.1`, hold them, install verified Helm 3.22.2, and configure host prerequisites without rebooting.
- [ ] Configure/restart only host containerd, verify CRI v1/SystemdCgroup, and prove Snap Docker containers remain connected.
- [ ] Initialize kubeadm from the versioned config, install pinned Calico 3.33.1, configure NetworkManager/UFW narrowly, and allow control-plane scheduling.
- [ ] Verify Node Ready, kubelet, Calico, CoreDNS, Pod DNS/Service connectivity, Job completion, Pod recreation, and Docker connectivity.
- [ ] Record outputs and resource state in the runbook; commit accepted K1 evidence.

### Task 4: Persistent authenticated SeaweedFS

**Files:**
- Modify: `docs/infra/local-kubernetes-seaweedfs.md`

**Interfaces:**
- Consumes: Task 3 healthy cluster and Task 2 namespace/PV/PVC/values/secret interface
- Produces: authenticated S3 service, `se363-lakehouse`, retained JSONL object, and verdict `SEAWEEDFS_OBJECT_STORAGE_READY`

- [ ] Render chart 4.57.0 and assert one All-in-One workload mounts `se363-seaweedfs-data` at `/data`, with no `emptyDir`, NodePort, LoadBalancer, or plaintext credentials.
- [ ] Create `/var/lib/se363/seaweedfs`, apply namespace/PV/PVC, generate or reuse the S3 Secret, and install the pinned chart.
- [ ] Verify Pod/Service/PV/PVC health and bucket availability without printing credentials.
- [ ] Port-forward to `127.0.0.1:8333`; prove anonymous write rejection and authenticated put/list/get with matching SHA-256.
- [ ] Delete only the SeaweedFS Pod, wait for recreation, then repeat get/hash and bucket/object checks.
- [ ] Record CPU/memory/disk use and all K2 evidence; commit accepted storage evidence.

### Task 5: Final preservation audit and phase verdict

**Files:**
- Modify: `docs/infra/local-kubernetes-seaweedfs.md`
- Modify: `infra/kubernetes/README.md`

**Interfaces:**
- Consumes: Tasks 1–4 acceptance evidence
- Produces: final reproducibility/data-safety runbook and `PHASE_1_KUBERNETES_SEAWEEDFS_ACCEPTED` or exact partial verdict

- [ ] Recheck host resources, Internet/DNS, GPU, Docker containers/networks/volumes, SE363/E-Wallet Git, JSONL records, and Bronze/Silver Delta logs.
- [ ] Validate manifests client-side/server-side where applicable, Helm lint/template, shell syntax, infra tests, full tests, and `git diff --check`.
- [ ] Inspect all tracked changes for credentials and generated kubeconfig/private material.
- [ ] Update operations, safe redeployment, backup/restore, limitations, evidence, and next-gate sections.
- [ ] Commit verified documentation, report final commit SHA and clean working tree, and stop before Phase 2.

## Final verification

- [ ] `kubectl get nodes` shows the single node `Ready`.
- [ ] `kubectl get pods -A` shows all critical Kubernetes/Calico/SeaweedFS Pods healthy.
- [ ] The network Job succeeded and Docker connectivity still works.
- [ ] S3 anonymous write failed; authenticated object hash matched before and after Pod recreation.
- [ ] Existing Docker volumes/networks, Git HEADs, JSONL and Delta logs are intact.
- [ ] Full tests and configuration checks pass; no secrets are tracked.

