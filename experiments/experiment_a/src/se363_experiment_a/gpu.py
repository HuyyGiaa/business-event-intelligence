"""Device selection without silent CPU fallback, GPU memory accounting and the pre-training memory probe."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import torch


class DeviceError(RuntimeError):
    pass


def resolve_device(requested: str, allow_cpu: bool) -> torch.device:
    """``cuda`` must be available when requested; ``cpu`` only when the profile allows it (smoke tests)."""
    if requested == "cuda":
        if not torch.cuda.is_available():
            raise DeviceError("CUDA requested but not available (no silent CPU fallback)")
        return torch.device("cuda")
    if requested == "cpu":
        if not allow_cpu:
            raise DeviceError("CPU execution is only allowed by the smoke profile")
        return torch.device("cpu")
    raise DeviceError(f"unknown device {requested!r}")


def autocast(device: torch.device, bf16: bool):  # noqa: ANN201 - context manager
    if bf16 and device.type == "cuda":
        if not torch.cuda.is_bf16_supported():
            raise DeviceError("BF16 requested but the GPU does not support it")
        return torch.autocast("cuda", dtype=torch.bfloat16)
    if bf16 and device.type == "cpu":
        return torch.autocast("cpu", dtype=torch.bfloat16, enabled=False)
    return torch.autocast(device.type, enabled=False)


def device_report(device: torch.device) -> dict[str, Any]:
    info: dict[str, Any] = {"device": str(device), "torch": torch.__version__, "cuda_build": torch.version.cuda}
    if device.type == "cuda":
        p = torch.cuda.get_device_properties(device)
        info.update(
            gpu_name=p.name,
            gpu_total_memory_gib=round(p.total_memory / 2**30, 2),
            compute_capability=f"{p.major}.{p.minor}",
            bf16_supported=torch.cuda.is_bf16_supported(),
            cudnn=torch.backends.cudnn.version(),
        )
    return info


def reset_peak(device: torch.device) -> None:
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)


def peak_memory(device: torch.device) -> dict[str, Any]:
    """Measured peak GPU memory (allocated by tensors and reserved by the caching allocator); N/A on CPU."""
    if device.type != "cuda":
        return {"peak_gpu_allocated_gib": None, "peak_gpu_reserved_gib": None, "note": "N/A: CPU run"}
    return {
        "peak_gpu_allocated_gib": round(torch.cuda.max_memory_allocated(device) / 2**30, 3),
        "peak_gpu_reserved_gib": round(torch.cuda.max_memory_reserved(device) / 2**30, 3),
    }


def memory_probe(step: Callable[[], None], device: torch.device, budget_gib: float, repeats: int = 2) -> dict[str, Any]:
    """Run ``step`` (one forward + backward on the largest batch the run will see) and compare the measured
    peak to ``budget_gib``. Raises when the budget is exceeded or CUDA runs out of memory."""
    reset_peak(device)
    started = time.perf_counter()
    try:
        for _ in range(repeats):
            step()
    except torch.OutOfMemoryError as exc:
        raise DeviceError(f"GPU memory preflight: out of memory ({exc})") from exc
    result = {
        "measured": True,
        "seconds": round(time.perf_counter() - started, 3),
        "budget_gib": budget_gib,
        **peak_memory(device),
    }
    peak = result.get("peak_gpu_reserved_gib")
    result["within_budget"] = None if peak is None else peak <= budget_gib
    if peak is not None and peak > budget_gib:
        raise DeviceError(f"GPU memory preflight: {peak} GiB reserved > budget {budget_gib} GiB")
    return result


def parameter_counts(model: torch.nn.Module) -> dict[str, int]:
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return {"total_parameters": int(total), "trainable_parameters": int(trainable)}
