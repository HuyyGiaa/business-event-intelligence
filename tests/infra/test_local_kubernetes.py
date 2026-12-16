"""Acceptance tests for the local Kubernetes and SeaweedFS configuration."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
K8S = ROOT / "infra" / "kubernetes"


def read(relative_path: str) -> str:
    """Return a tracked infrastructure file as UTF-8 text."""

    return (K8S / relative_path).read_text(encoding="utf-8")


class BootstrapConfigurationTests(unittest.TestCase):
    """Pin the host runtime and kubeadm safety decisions."""

    def test_containerd_uses_systemd_cgroups_and_cri_v1_defaults(self) -> None:
        config = read("bootstrap/containerd-config.toml")
        self.assertIn("version = 3", config)
        self.assertIn("disabled_plugins = []", config)
        self.assertIn("SystemdCgroup = true", config)
        self.assertIn("registry.k8s.io/pause:3.10.1", config)

    def test_kubeadm_pins_versions_networks_runtime_and_swap_policy(self) -> None:
        config = read("bootstrap/kubeadm-config.yaml")
        expected = (
            "kubernetesVersion: v1.37.4",
            "criSocket: unix:///run/containerd/containerd.sock",
            "podSubnet: 10.244.0.0/16",
            "serviceSubnet: 10.96.0.0/12",
            "cgroupDriver: systemd",
            "failSwapOn: false",
            "swapBehavior: NoSwap",
        )
        for value in expected:
            with self.subTest(value=value):
                self.assertIn(value, config)

    def test_networkmanager_leaves_calico_interfaces_unmanaged(self) -> None:
        config = read("bootstrap/NetworkManager-calico.conf")
        for interface in ("cali*", "tunl*", "vxlan.calico"):
            with self.subTest(interface=interface):
                self.assertIn(f"interface-name:{interface}", config)


class CalicoConfigurationTests(unittest.TestCase):
    """Pin Calico's non-overlapping single-node network."""

    def test_calico_is_pinned_to_the_kubeadm_pod_cidr(self) -> None:
        values = read("calico/values.yaml")
        self.assertIn("cidr: 10.244.0.0/16", values)
        self.assertIn("bgp: Disabled", values)
        self.assertIn("encapsulation: VXLAN", values)
        self.assertIn("natOutgoing: Enabled", values)


class SeaweedFSConfigurationTests(unittest.TestCase):
    """Prove the All-in-One workload uses retained authenticated storage."""

    def test_namespace_isolated_for_se363_storage(self) -> None:
        manifest = read("namespace.yaml")
        self.assertIn("name: se363-storage", manifest)
        self.assertIn("app.kubernetes.io/part-of: se363", manifest)

    def test_local_volume_is_retained_and_node_bound(self) -> None:
        pv = read("storage/local-pv.yaml")
        pvc = read("storage/local-pvc.yaml")
        for value in (
            "storage: 30Gi",
            "persistentVolumeReclaimPolicy: Retain",
            "path: /var/lib/se363/seaweedfs",
            "storageClassName: se363-local-retain",
            "huyy-giaa-system-product-name",
        ):
            with self.subTest(value=value):
                self.assertIn(value, pv)
        self.assertIn("name: se363-seaweedfs-data", pvc)
        self.assertIn("volumeName: se363-seaweedfs-pv", pvc)
        self.assertIn("storageClassName: se363-local-retain", pvc)

    def test_all_in_one_mounts_existing_claim_with_private_s3(self) -> None:
        values = read("storage/seaweedfs-values.yaml")
        expected = (
            "enabled: true",
            'imageOverride: chrislusf/seaweedfs:4.57',
            "type: existingClaim",
            "claimName: se363-seaweedfs-data",
            "enableAuth: true",
            "existingConfigSecret: se363-seaweedfs-s3",
            "type: ClusterIP",
            "name: se363-lakehouse",
        )
        for value in expected:
            with self.subTest(value=value):
                self.assertIn(value, values)
        self.assertNotIn("NodePort", values)
        self.assertNotIn("LoadBalancer", values)
        self.assertNotIn("emptyDir", values)

    def test_resources_are_bounded_for_the_shared_workstation(self) -> None:
        values = read("storage/seaweedfs-values.yaml")
        for value in ("cpu: 100m", "cpu: 1000m", "memory: 256Mi", "memory: 2Gi"):
            with self.subTest(value=value):
                self.assertIn(value, values)

    def test_secret_script_is_idempotent_and_does_not_print_credentials(self) -> None:
        script = read("storage/create-s3-secret.sh")
        self.assertIn("set -Eeuo pipefail", script)
        self.assertRegex(script, r'kubectl --namespace .* get secret')
        self.assertIn("openssl rand", script)
        self.assertIn("--dry-run=client", script)
        credential_writes = [
            line for line in script.splitlines() if line.startswith("printf")
        ]
        self.assertEqual(len(credential_writes), 4)
        for line in credential_writes:
            with self.subTest(line=line):
                self.assertIn('>"$secret_dir/', line)

    def test_tracked_configuration_contains_no_literal_credentials(self) -> None:
        texts = "\n".join(
            path.read_text(encoding="utf-8")
            for path in K8S.rglob("*")
            if path.is_file()
        )
        credential_patterns = (
            r"(?i)accessKey:\s*[A-Za-z0-9]{12,}",
            r"(?i)secretKey:\s*[A-Za-z0-9]{20,}",
            r"AKIA[0-9A-Z]{16}",
        )
        for pattern in credential_patterns:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, texts))


class AcceptanceWorkloadTests(unittest.TestCase):
    """Keep the synthetic cluster-network test small and bounded."""

    def test_network_smoke_is_a_bounded_job(self) -> None:
        manifest = read("acceptance/network-smoke.yaml")
        self.assertIn("kind: Job", manifest)
        self.assertIn("backoffLimit: 1", manifest)
        self.assertIn("activeDeadlineSeconds: 120", manifest)
        self.assertIn("nslookup", manifest)
        self.assertIn("wget", manifest)

    def test_five_source_discovery_is_one_bounded_indexed_campaign(self) -> None:
        manifest = read("phase2/five-source-discovery-job.yaml")
        self.assertIn("completionMode: Indexed", manifest)
        self.assertIn("completions: 5", manifest)
        self.assertIn("parallelism: 5", manifest)
        self.assertEqual(manifest.count('"source":'), 5)
        self.assertIn("historical-discover-indexed", manifest)
        self.assertIn("2026-12-13T00:00:00+07:00", manifest)
        self.assertIn("imagePullPolicy: Never", manifest)
        self.assertIn("cpu: 300m", manifest)
        self.assertIn("memory: 256Mi", manifest)
        self.assertNotIn("hostPath", manifest)
        self.assertNotIn("emptyDir", manifest)


    def test_fulltext_crawl_is_bounded_indexed_and_read_only_mounted(self) -> None:
        manifest = read("phase2/fulltext-crawl-job.yaml")
        self.assertIn("completionMode: Indexed", manifest)
        self.assertIn("parallelism: 5", manifest)
        self.assertIn("historical-crawl-indexed", manifest)
        self.assertIn("activeDeadlineSeconds: 3600", manifest)
        self.assertIn("2026-12-13T00:00:00+07:00", manifest)
        self.assertEqual(manifest.count('"max_articles":'), 5)
        self.assertEqual(manifest.count("readOnly: true"), 3)
        self.assertNotIn("emptyDir", manifest)
        script = read("phase2/run-fulltext-batch.sh")
        self.assertIn("refusing overlap", script)
        self.assertNotIn("kubectl delete", script)

    def test_manifests_do_not_hardcode_one_machine_checkout(self) -> None:
        for name in ("collector-job.yaml", "fulltext-crawl-job.yaml"):
            self.assertNotIn("/home/", read(f"phase2/{name}"))
        for name in ("run-phase2.sh", "run-fulltext-batch.sh"):
            self.assertIn("/opt/se363-repo", read(f"phase2/{name}"))


class PhaseScriptsTests(unittest.TestCase):
    """Keep privileged bootstrap and live acceptance explicit and bounded."""

    def test_host_installer_simulates_packages_and_never_resets_or_reboots(self) -> None:
        script = read("bootstrap/install-host.sh")
        for value in (
            "set -Eeuo pipefail",
            "apt-get --simulate install",
            "kubelet=1.37.4-1.1",
            "kubeadm=1.37.4-1.1",
            "kubectl=1.37.4-1.1",
            "apt-mark hold",
            "kubeadm init --config",
            "io.containerd.grpc.v1",
            "snap.docker",
            "containerd.io=2.3.6-1~ubuntu.26.04~resolute",
            "0d51e79668678f0e92a116ae4092226ed24b1479d58760f1c3ac9c2880f28b28",
            "approved_removals=(containerd docker.io runc)",
            "approved_installs=(containerd.io)",
            "ctr namespaces list --quiet",
            'ctr --namespace "$namespace" containers list --quiet',
            'ctr --namespace "$namespace" tasks list --quiet',
            "/snap/docker/current/bin/docker",
            "snap-docker-volumes-before.txt",
            "snap-docker-networks-before.txt",
            "verify_required_data_volumes",
            "se363-jsonl-before.sha256",
            "ewallet-data-ai-platform_minio-data",
            "se363-p12b-pilot_bronze-data",
            "snap-docker-state-preflight-1.txt",
            '(.State.Health.Status // "none")',
            "sleep 30",
            "less than five minutes uptime",
            "ipaddress.ip_network(\"10.244.0.0/16\")",
            "ipaddress.ip_network(\"10.96.0.0/12\")",
        ):
            with self.subTest(value=value):
                self.assertIn(value, script)
        for forbidden in ("kubeadm reset", "swapoff"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, script)
        self.assertIn('"$snap_docker" ps -a --no-trunc', script)
        self.assertIn("systemctl show --property=MainPID --value snap.docker.dockerd.service", script)
        self.assertIn("pgrep -a -x containerd", script)
        self.assertEqual(script.count("systemctl is-active docker.service"), 1)
        self.assertNotIn("{{.Status}}", script)
        self.assertIn('/var/snap/docker/common/var-lib-docker', script)
        self.assertIn('/run/snap.docker/containerd/containerd.sock', script)
        self.assertIn('"$snap_docker" ps --filter status=running', script)
        self.assertIn("/var/lib/etcd", script)
        self.assertIn("/etc/kubernetes/pki", script)
        self.assertIn(".State.StartedAt", script)
        self.assertIn(".RestartCount", script)
        self.assertLess(
            script.index("/etc/kubernetes/admin.conf"), script.index("apt-get update")
        )
        self.assertNotRegex(
            script,
            r"(?m)^\s*(sudo\s+)?(reboot|shutdown\s+-r|systemctl\s+reboot)\b",
        )

    def test_phase_deployer_renders_pinned_charts_before_install(self) -> None:
        script = read("deploy-phase1.sh")
        for value in (
            "v3.33.1",
            "4.57.0",
            "create-s3-secret.sh",
            "kubectl apply",
            "rollout status",
        ):
            with self.subTest(value=value):
                self.assertIn(value, script)
        self.assertRegex(script, r'"\$helm_bin" template')
        self.assertRegex(script, r'"\$helm_bin" upgrade --install')
        self.assertIn('[[ "$($helm_bin version --short)" != v3.22.2+* ]]', script)
        self.assertIn("patched_seaweed_chart", script)
        self.assertIn('/snap/docker/current/bin/docker', script)
        self.assertIn("projectcalico.org.v3-v3.33.1.tgz", script)
        self.assertIn(
            "9c85b80934e8759b75ceec4831925b379ca72e3946b7c659c0458b6c4b1ba478",
            script,
        )
        self.assertIn(
            "admissionregistration.k8s.io/v1/MutatingAdmissionPolicy", script
        )
        self.assertIn("kubectl apply --server-side", script)
        self.assertIn("until kubectl get tigerastatus calico", script)
        self.assertIn(
            '"$helm_bin" lint "$calico_crd_chart" --kube-version 1.37.4\n'
            '"$helm_bin" template calico-crds',
            script,
        )
        self.assertIn("templates/sftp/sftp-secret.yaml", script)
        self.assertIn("install -m 0644 /dev/null", script)
        self.assertIn('>"$render_dir/seaweedfs.yaml"', script)
        self.assertIn("snap-docker-running-baseline.txt", script)
        self.assertIn("snap-docker-volumes-after-calico.txt", script)
        self.assertIn("snap-docker-networks-after-calico.txt", script)
        self.assertIn(".State.StartedAt", script)
        self.assertLess(
            script.index("kubectl apply --server-side"),
            script.index('"$helm_bin" upgrade --install tigera-operator'),
        )
        self.assertLess(
            script.index('"$helm_bin" template seaweedfs'),
            script.index("create-s3-secret.sh"),
        )

    def test_acceptance_recreates_pod_and_compares_hashes(self) -> None:
        script = read("acceptance/verify-phase1.sh")
        for value in (
            "--address 127.0.0.1",
            "sha256sum",
            "AWS_ACCESS_KEY_ID",
            "anonymous",
            "kubectl delete pod",
            "rollout status",
            '"$docker_cli" info',
            "/snap/docker/current/bin/docker",
            "awscli==1.46.3",
            "LIVE_K8S_STORAGE_ACCEPTANCE_PASSED",
            "tigerastatus/calico",
            "se363-seaweedfs-pv",
        ):
            with self.subTest(value=value):
                self.assertIn(value, script)
        for forbidden in ("docker volume rm", "docker network rm", "kubeadm reset"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, script)
        self.assertIn('[ "$anonymous_status" != 403 ]', script)
        self.assertNotIn("PHASE_1_KUBERNETES_SEAWEEDFS_ACCEPTED", script)
        self.assertNotIn("du -sh /var/lib/se363/seaweedfs 2>/dev/null || true", script)


if __name__ == "__main__":
    unittest.main()
