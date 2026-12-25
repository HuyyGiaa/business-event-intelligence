"""Hardware and software environment report (no credentials, no user paths beyond the repo)."""

from __future__ import annotations

import platform
import resource
import shutil
import subprocess
import sys
import threading
from importlib import metadata
from pathlib import Path
from typing import Any


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return ""


def _cmd(args: list[str]) -> str:
    if shutil.which(args[0]) is None:
        return ""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def peak_rss_mb() -> float:
    """Peak resident set size of this process in MiB (Linux reports KiB)."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def hardware_report() -> dict[str, Any]:
    cpuinfo = _read("/proc/cpuinfo")
    model = next(
        (ln.split(":", 1)[1].strip() for ln in cpuinfo.splitlines() if ln.startswith("model name")), ""
    )
    meminfo = _read("/proc/meminfo")
    mem_kb = next((int(ln.split()[1]) for ln in meminfo.splitlines() if ln.startswith("MemTotal")), 0)
    gpus = [ln for ln in _cmd(["lspci"]).splitlines() if any(k in ln for k in ("VGA", "3D", "Display"))]
    nvidia = _cmd(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    try:
        import llama_cpp

        llama_info = llama_cpp.llama_print_system_info().decode()
        gpu_offload = bool(llama_cpp.llama_supports_gpu_offload())
    except Exception:  # pragma: no cover - engine not installed in this environment
        llama_info, gpu_offload = "", False
    return {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_model": model,
        "logical_cpus": cpuinfo.count("processor\t:"),
        "ram_gib": round(mem_kb / 1024 / 1024, 1),
        "pci_display_devices": gpus,
        "nvidia_smi": nvidia or None,
        "nvidia_driver_loaded": Path("/proc/driver/nvidia").exists(),
        "cuda_device_visible": bool(nvidia),
        "llama_cpp_system_info": llama_info,
        "llama_cpp_gpu_offload_supported": gpu_offload,
        "target_accelerators": "NVIDIA RTX 3090 or RTX 4090, 24 GB (Vast.ai)",
        "target_accelerator_visible": any(k in nvidia for k in ("3090", "4090")),
    }


def package_versions() -> dict[str, str]:
    out = {}
    for name in (
        "llama_cpp_python",
        "se363-nlp-core",
        "se363-initial-baseline",
        "numpy",
        "jinja2",
        "diskcache",
    ):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return out


class GpuMemorySampler:
    """Polls ``nvidia-smi`` in a background thread and keeps the peak used memory (MiB) per device.

    The peak includes every process on the GPU (nvidia-smi reports device-wide usage); the value is None
    when no NVIDIA device is visible. Use as a context manager around model loading and inference.
    """

    def __init__(self, interval_s: float = 0.5) -> None:
        self.interval_s = interval_s
        self.available = shutil.which("nvidia-smi") is not None and bool(_query_gpu_memory())
        self.baseline_mib: int | None = None
        self.peak_mib: int | None = None
        self.utilization: list[int] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _poll(self) -> None:
        while not self._stop.is_set():
            used = _query_gpu_memory()
            if used:
                current = max(used)
                self.peak_mib = current if self.peak_mib is None else max(self.peak_mib, current)
            util = _query_gpu("utilization.gpu")
            if util:
                self.utilization.append(max(util))
            self._stop.wait(self.interval_s)

    def __enter__(self) -> GpuMemorySampler:
        if self.available:
            used = _query_gpu_memory()
            self.baseline_mib = max(used) if used else None
            self._thread = threading.Thread(target=self._poll, name="gpu-memory-sampler", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "baseline_used_mib": self.baseline_mib,
            "peak_used_mib": self.peak_mib,
            "mean_utilization_pct": round(sum(self.utilization) / len(self.utilization), 1)
            if self.utilization
            else None,
            "utilization_samples": len(self.utilization),
            "method": f"nvidia-smi memory.used + utilization.gpu every {self.interval_s:.1f}s (device-wide)",
        }


def _query_gpu_memory() -> list[int]:
    return _query_gpu("memory.used")


def _query_gpu(field: str) -> list[int]:
    out = _cmd(["nvidia-smi", f"--query-gpu={field}", "--format=csv,noheader,nounits"])
    values = []
    for line in out.splitlines():
        try:
            values.append(int(line.strip()))
        except ValueError:
            continue
    return values
