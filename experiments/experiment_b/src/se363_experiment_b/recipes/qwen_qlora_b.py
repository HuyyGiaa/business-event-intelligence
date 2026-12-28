"""B06: Qwen3-4B QLoRA on the B01 request format (Experiment A's ``LoraRecipe``, ``load_base``, ``add_lora``
reused unchanged; NF4 double quantisation, BF16 compute, LoRA r16/alpha32/dropout0.05 on all projections).
Validation loss on inner-val examples; the adapter is saved in PEFT format for vLLM LoRA inference."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from se363_experiment_a.recipes.qwen_lora import LoraRecipe, add_lora, load_base

__all__ = ["QloraRecipe", "add_lora", "load_base", "save_adapter"]


class QloraRecipe(LoraRecipe):
    def batch_weight(self, batch: Sequence[dict[str, Any]]) -> int:
        return len(batch)

    def val_batches(self) -> list[list[dict[str, Any]]]:
        return [self.dev[i : i + self.batch_size] for i in range(0, len(self.dev), self.batch_size)]


def save_adapter(model: Any, state: dict[str, Any], out_dir: Path) -> list[str]:
    """``adapter_config.json`` + ``adapter_model.safetensors`` of ``state`` (PEFT format, as vLLM loads it)."""
    from peft import set_peft_model_state_dict

    set_peft_model_state_dict(model, state)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError(out_dir)
    model.save_pretrained(str(out_dir), safe_serialization=True)
    return sorted(p.name for p in out_dir.iterdir())
