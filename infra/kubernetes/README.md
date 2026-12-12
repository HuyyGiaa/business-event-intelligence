# Native local Kubernetes

This directory contains the pinned configuration for the SE363 single-node
Kubernetes 1.37.4 and SeaweedFS 4.57 environment. The authoritative operating
procedure and acceptance evidence are in
[`docs/infra/local-kubernetes-seaweedfs.md`](../../docs/infra/local-kubernetes-seaweedfs.md).

Tracked files never contain S3 credentials or kubeconfig material. Create the live
Secret with `storage/create-s3-secret.sh`; it reuses an existing Secret and does not
display credential values.

The local PV reports 30 GiB to Kubernetes but does not reserve or quota 30 GiB on the
root filesystem. Monitor `/var/lib/se363/seaweedfs` and the root filesystem directly.
