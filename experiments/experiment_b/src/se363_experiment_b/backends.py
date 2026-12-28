"""Generation backends for Experiment B: the Initial Baseline vLLM backend (unchanged sampling, constrained
JSON, context check), extended with the B07 pass-1 schema and, for B06, a LoRA adapter on the BF16 base.

``ScriptedBackend`` answers without a model (CPU smoke tests only); its scores are meaningless."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from se363_baseline.backend import Generation, VllmBackend
from se363_baseline.config import BaselineConfig

from se363_experiment_b.prompting import SCHEMAS


class BVllmBackend(VllmBackend):
    """``VllmBackend`` with the Experiment B task schemas. With ``lora_dir`` the engine is created with LoRA
    enabled (rank <= 16) and every request carries the adapter; base weights are the pinned BF16 snapshot."""

    def __init__(self, config: BaselineConfig, lora_dir: Path | None = None, max_lora_rank: int = 16) -> None:
        engine = None
        if lora_dir is not None:
            engine = _LoraEngine(
                _make_llm(config, enable_lora=True, max_lora_rank=max_lora_rank, max_loras=1), Path(lora_dir)
            )
        super().__init__(config, verify_files=True, engine=engine)
        if config.runtime.constrained_json:
            self._schemas.update({k: json.loads(json.dumps(v)) for k, v in SCHEMAS.items()})
        if lora_dir is not None:
            self._meta["lora_adapter"] = str(lora_dir)


def _make_llm(config: BaselineConfig, **extra: Any) -> Any:
    """The same ``vllm.LLM`` arguments as :class:`VllmBackend`, plus ``extra``."""
    import os

    from vllm import LLM

    os.environ["VLLM_USE_FLASHINFER_SAMPLER"] = "1" if config.vllm.flashinfer_sampler else "0"
    rt, vc = config.runtime, config.vllm
    return LLM(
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
        disable_log_stats=False,
        generation_config="vllm",
        **extra,
    )


class _LoraEngine:
    """Forwards ``generate`` with a fixed ``LoRARequest``; everything else to the wrapped engine."""

    def __init__(self, llm: Any, adapter: Path) -> None:
        from vllm.lora.request import LoRARequest

        self._llm = llm
        self._request = LoRARequest("b06_adapter", 1, str(adapter))

    def generate(self, prompts: Any, params: Any, use_tqdm: bool = False) -> Any:
        return self._llm.generate(prompts, params, use_tqdm=use_tqdm, lora_request=self._request)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._llm, name)


class ScriptedBackend:
    """Smoke tests only: no model. Returns an empty event / candidate list for every request and counts tokens
    with the real Qwen3 tokenizer, so planning, rendering, checkpointing, post-processing and scoring run."""

    batch_size = 8

    def __init__(self, count: Any, n_ctx: int) -> None:
        self.count_tokens = count
        self.n_ctx = n_ctx

    def generate_batch(self, prompts: Sequence[str], task: str, max_tokens: int) -> list[Generation]:
        text = '{"candidates": []}' if task == "b07p1" else '{"events": []}'
        out = []
        for p in prompts:
            n = self.count_tokens(p)
            if n + max_tokens > self.n_ctx:
                out.append(
                    Generation("", n, 0, "error", None, None, "prompt plus output budget exceeds the context window")
                )
            else:
                out.append(Generation(text, n, 6, "stop", None))
        return out

    def metadata(self) -> dict[str, str]:
        return {"engine": "scripted smoke backend (no model)"}
