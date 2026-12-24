"""Inference backends behind one protocol.

- ``VllmBackend``: Qwen/Qwen3-4B in BF16 with vLLM offline batched inference (primary, GPU only).
- ``LlamaCppBackend``: Qwen3-4B GGUF Q4_K_M with llama.cpp (local fallback, chosen explicitly in the config).

There is no automatic fallback between engines or to the CPU: a backend that cannot run raises
``BackendUnavailable``. Engines are imported lazily, so unit tests never load a model.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from se363_nlp_core.io import sha256_file

from se363_baseline.config import TASKS, BaselineConfig
from se363_baseline.prompting import STOP, schema_json

LOG = logging.getLogger("se363.baseline.backend")
CONTEXT_OVERFLOW = "prompt plus output budget exceeds the context window"


@dataclass(frozen=True)
class Generation:
    """One completed request. ``latency_s`` is the per-request latency when the engine measures it
    (llama.cpp: wall time of the sequential call; vLLM: engine time from queueing to the last token,
    which includes waiting for other requests of the batch), otherwise None. ``error`` marks a request
    rejected before generation (for example a prompt that does not fit the context window)."""

    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str
    latency_s: float | None
    timing: dict[str, Any] | None = None
    error: str | None = None


class Backend(Protocol):
    batch_size: int

    def count_tokens(self, text: str) -> int: ...

    def generate_batch(self, prompts: Sequence[str], task: str, max_tokens: int) -> list[Generation]: ...


class ModelFileError(RuntimeError):
    """The model file is missing or differs from the pinned checksum."""


class BackendUnavailable(RuntimeError):
    """The configured engine cannot run here (missing package, no CUDA, no GPU offload)."""


def git_blob_sha1(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def verify_snapshot(directory: Path, files: dict[str, str]) -> dict[str, str]:
    """Check every pinned file of a model snapshot; return name -> verified digest."""
    if not directory.is_dir():
        raise ModelFileError(f"model snapshot directory not found: {directory}")
    verified = {}
    for name, digest in sorted(files.items()):
        path = directory / name
        if not path.is_file():
            raise ModelFileError(f"missing model file: {path}")
        kind, _, expected = digest.partition(":")
        actual = sha256_file(path) if kind == "sha256" else git_blob_sha1(path)
        if actual != expected:
            raise ModelFileError(f"{name}: {kind} {actual} differs from the pinned {expected}")
        verified[name] = digest
    return verified


def create_backend(config: BaselineConfig) -> Backend:
    """Instantiate the engine named in the config; never substitutes another one."""
    if config.runtime.backend == "vllm":
        return VllmBackend(config)
    if config.runtime.backend == "llama_cpp":
        return LlamaCppBackend(config)
    raise BackendUnavailable(f"unknown backend {config.runtime.backend!r}")


# --------------------------------------------------------------------------------------------- vLLM


def request_timing(metrics: Any) -> dict[str, Any] | None:
    """Per-request timing from vLLM's RequestStateStats (engine-core monotonic timestamps)."""
    if metrics is None or not getattr(metrics, "last_token_ts", 0.0):
        return None
    queued = float(getattr(metrics, "queued_ts", 0.0))
    scheduled = float(getattr(metrics, "scheduled_ts", 0.0))
    first = float(getattr(metrics, "first_token_ts", 0.0))
    last = float(metrics.last_token_ts)
    return {
        "queued_to_last_token_s": round(last - queued, 4) if queued else None,
        "scheduled_to_last_token_s": round(last - scheduled, 4) if scheduled else None,
        "first_token_latency_s": round(float(getattr(metrics, "first_token_latency", 0.0)), 4),
        "decode_s": round(last - first, 4) if first else None,
        "num_preemptions": int(getattr(metrics, "num_preemptions", 0)),
    }


class VllmBackend:
    """Offline batched inference with vLLM: one ``LLM.generate`` call per batch of requests."""

    def __init__(self, config: BaselineConfig, verify_files: bool = True, engine: Any = None) -> None:
        if config.vllm is None:
            raise BackendUnavailable("the config has no [vllm] table")
        # Pinned in the config (and the fingerprint), applied before vLLM is imported. It is read by
        # the engine process, so a value already set in the shell must agree with the config.
        wanted = "1" if config.vllm.flashinfer_sampler else "0"
        current = os.environ.get("VLLM_USE_FLASHINFER_SAMPLER")
        if current is not None and current != wanted:
            raise BackendUnavailable(
                f"VLLM_USE_FLASHINFER_SAMPLER={current} contradicts vllm.flashinfer_sampler in the config"
            )
        os.environ["VLLM_USE_FLASHINFER_SAMPLER"] = wanted
        try:
            import torch
            import vllm
            from vllm import LLM, SamplingParams
            from vllm.sampling_params import StructuredOutputsParams
        except ImportError as exc:
            raise BackendUnavailable("vLLM is not installed (uv sync --locked --extra vllm)") from exc
        if not torch.cuda.is_available():
            raise BackendUnavailable("no CUDA device is visible: vLLM will not run (no CPU fallback)")
        self._config = config
        self._sampling_cls = SamplingParams
        self._structured_cls = StructuredOutputsParams
        self.verified_files = verify_snapshot(config.model.path, config.model.files) if verify_files else {}
        rt, vc = config.runtime, config.vllm
        start = time.perf_counter()
        self._llm = (
            engine
            if engine is not None
            else LLM(
                model=str(config.model.path),
                tokenizer=str(config.model.path),
                dtype=vc.dtype,
                seed=rt.seed,
                max_model_len=rt.n_ctx,
                gpu_memory_utilization=vc.gpu_memory_utilization,
                max_num_seqs=vc.max_num_seqs,
                max_num_batched_tokens=vc.max_num_batched_tokens,
                enable_prefix_caching=vc.enable_prefix_caching,
                enforce_eager=vc.enforce_eager,
                tensor_parallel_size=1,
                disable_log_stats=False,  # needed for per-request timestamps in RequestOutput.metrics
                generation_config="vllm",  # do not inject sampling defaults from generation_config.json
            )
        )
        self.load_seconds = time.perf_counter() - start
        self._tokenizer = self._llm.get_tokenizer()
        self._schemas = {t: json.loads(schema_json(t)) for t in TASKS} if rt.constrained_json else {}
        self.batch_size = vc.batch_size
        self.gpu_offload_supported = True
        self._meta = {
            "engine": "vllm",
            "vllm_version": str(vllm.__version__),
            "torch_version": str(torch.__version__),
            "torch_cuda": str(torch.version.cuda),
            "gpu_name": str(torch.cuda.get_device_name(0)),
            "gpu_capability": ".".join(map(str, torch.cuda.get_device_capability(0))),
            **{k: v for k, v in sorted(os.environ.items()) if k.startswith("VLLM_")},
            "chat_template_sha256": hashlib.sha256(
                str(getattr(self._tokenizer, "chat_template", "")).encode("utf-8")
            ).hexdigest(),
        }
        LOG.info("vLLM loaded %s in %.1fs (%s)", config.model.repo, self.load_seconds, self._meta["gpu_name"])

    def metadata(self) -> dict[str, str]:
        return dict(self._meta)

    def tokens(self, text: str) -> list[int]:
        return list(self._tokenizer.encode(text, add_special_tokens=False))

    def count_tokens(self, text: str) -> int:
        return len(self.tokens(text))

    def sampling_params(self, task: str, max_tokens: int) -> Any:
        gen, rt = self._config.generation, self._config.runtime
        schema = self._schemas.get(task)
        return self._sampling_cls(
            temperature=gen.temperature,
            top_p=gen.top_p,
            top_k=gen.top_k,
            min_p=gen.min_p,
            presence_penalty=gen.presence_penalty,
            repetition_penalty=gen.repeat_penalty,
            max_tokens=max_tokens,
            seed=rt.seed,
            stop=list(STOP),
            structured_outputs=self._structured_cls(json=schema) if schema is not None else None,
        )

    def generate_batch(self, prompts: Sequence[str], task: str, max_tokens: int) -> list[Generation]:
        results: list[Generation | None] = [None] * len(prompts)
        batch, index = [], []
        for i, prompt in enumerate(prompts):
            ids = self.tokens(prompt)
            if len(ids) + max_tokens > self._config.runtime.n_ctx:
                results[i] = Generation("", len(ids), 0, "error", None, None, CONTEXT_OVERFLOW)
                continue
            batch.append({"prompt_token_ids": ids})
            index.append(i)
        if batch:
            params = [self.sampling_params(task, max_tokens) for _ in batch]
            outputs = self._llm.generate(batch, params, use_tqdm=False)  # same order as the input
            for i, out in zip(index, outputs, strict=True):
                completion = out.outputs[0]
                timing = request_timing(getattr(out, "metrics", None))
                results[i] = Generation(
                    text=completion.text,
                    prompt_tokens=len(out.prompt_token_ids or []),
                    completion_tokens=len(completion.token_ids),
                    finish_reason=str(completion.finish_reason),
                    latency_s=timing["queued_to_last_token_s"] if timing else None,
                    timing=timing,
                )
        return [r for r in results if r is not None]


# ---------------------------------------------------------------------------------------- llama.cpp


class LlamaCppBackend:
    """Seeded, optionally grammar-constrained completion with a pinned GGUF model (sequential)."""

    batch_size = 1

    def __init__(self, config: BaselineConfig, verify_sha: bool = True) -> None:
        try:
            import llama_cpp
            from llama_cpp import Llama, LlamaGrammar
        except ImportError as exc:
            raise BackendUnavailable("llama-cpp-python is not installed (uv sync --extra llamacpp)") from exc

        path = config.model.path
        if not path.exists():
            raise ModelFileError(f"model file not found: {path}")
        if verify_sha and sha256_file(path) != config.model.sha256:
            raise ModelFileError("model file SHA-256 differs from the pinned value")
        rt = config.runtime
        self.gpu_offload_supported = bool(llama_cpp.llama_supports_gpu_offload())
        if rt.n_gpu_layers != 0 and not self.gpu_offload_supported:
            raise BackendUnavailable(
                "n_gpu_layers != 0 but this llama-cpp-python build has no GPU offload (rebuild with CUDA)"
            )
        start = time.perf_counter()
        self._llm = Llama(
            model_path=str(path),
            n_ctx=rt.n_ctx,
            n_batch=rt.n_batch,
            n_threads=rt.n_threads,
            n_threads_batch=rt.n_threads,
            n_gpu_layers=rt.n_gpu_layers,
            seed=rt.seed,
            verbose=False,
        )
        self.load_seconds = time.perf_counter() - start
        self._config = config
        self._grammars = (
            {t: LlamaGrammar.from_json_schema(schema_json(t), verbose=False) for t in TASKS}
            if rt.constrained_json
            else {}
        )
        LOG.info(
            "model loaded in %.1fs (n_ctx=%d, threads=%d, n_gpu_layers=%d, gpu_offload_supported=%s)",
            self.load_seconds,
            rt.n_ctx,
            rt.n_threads,
            rt.n_gpu_layers,
            self.gpu_offload_supported,
        )

    def metadata(self) -> dict[str, str]:
        meta = {k: str(v) for k, v in self._llm.metadata.items() if not k.startswith("tokenizer.ggml.")}
        meta["engine"] = "llama_cpp"
        return meta

    def tokens(self, text: str) -> list[int]:
        return self._llm.tokenize(text.encode("utf-8"), add_bos=False, special=True)

    def count_tokens(self, text: str) -> int:
        return len(self.tokens(text))

    def generate(self, prompt: str, task: str, max_tokens: int) -> Generation:
        gen = self._config.generation
        prompt_tokens = self.tokens(prompt)
        if len(prompt_tokens) + max_tokens > self._config.runtime.n_ctx:
            return Generation("", len(prompt_tokens), 0, "error", None, None, CONTEXT_OVERFLOW)
        start = time.perf_counter()
        out = self._llm.create_completion(
            prompt_tokens,
            max_tokens=max_tokens,
            temperature=gen.temperature,
            top_k=gen.top_k,
            top_p=gen.top_p,
            min_p=gen.min_p,
            repeat_penalty=gen.repeat_penalty,
            presence_penalty=gen.presence_penalty,
            stop=STOP,
            seed=self._config.runtime.seed,
            grammar=self._grammars.get(task),
        )
        latency = time.perf_counter() - start
        choice = out["choices"][0]
        usage = out.get("usage", {})
        return Generation(
            text=choice["text"],
            prompt_tokens=int(usage.get("prompt_tokens", len(prompt_tokens))),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            finish_reason=str(choice.get("finish_reason")),
            latency_s=round(latency, 3),
        )

    def generate_batch(self, prompts: Sequence[str], task: str, max_tokens: int) -> list[Generation]:
        return [self.generate(p, task, max_tokens) for p in prompts]
