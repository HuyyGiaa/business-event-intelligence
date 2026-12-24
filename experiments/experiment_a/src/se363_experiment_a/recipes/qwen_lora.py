"""A08: Qwen3-4B with (Q)LoRA, trained on the A0 task format (see :func:`se363_experiment_a.qwen.sft_examples`).

* Base weights frozen; 4-bit NF4 with double quantisation and BF16 compute (QLoRA) on CUDA, or unquantised
  for the CPU smoke test with a tiny random Qwen3 of the same architecture.
* LoRA adapters on every attention and MLP projection; only adapter weights are trained and checkpointed.
* Objective: next-token cross-entropy on the assistant answer tokens only.
* Model selection on Dev loss per epoch; the selected adapter is merged into BF16 base weights so Dev
  inference runs through the unchanged vLLM pipeline of A00 (same sampling, constrained JSON)."""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch

from se363_experiment_a.training import TrainConfig

TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def load_base(
    path: str | Path,
    quantization: str,
    device: torch.device,
    gradient_checkpointing: bool,
    random_init_overrides: dict[str, Any] | None = None,
) -> Any:
    from transformers import AutoConfig, AutoModelForCausalLM

    if random_init_overrides is not None:  # smoke test only
        cfg = AutoConfig.from_pretrained(path)
        for k, v in random_init_overrides.items():
            setattr(cfg, k, v)
        if getattr(cfg, "layer_types", None) is not None:  # one entry per layer in recent Qwen3 configs
            cfg.layer_types = list(cfg.layer_types)[: cfg.num_hidden_layers]
        model = AutoModelForCausalLM.from_config(cfg)
    elif quantization == "nf4":
        from transformers import BitsAndBytesConfig

        if device.type != "cuda":
            raise RuntimeError("4-bit QLoRA needs CUDA (bitsandbytes)")
        bnb = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
        model = AutoModelForCausalLM.from_pretrained(
            path, quantization_config=bnb, dtype=torch.bfloat16, device_map={"": device.index or 0}
        )
    elif quantization == "none":
        model = AutoModelForCausalLM.from_pretrained(
            path, dtype=torch.bfloat16 if device.type == "cuda" else torch.float32
        )
    else:
        raise ValueError(f"unknown quantization {quantization!r}")
    if quantization == "nf4" and random_init_overrides is None:
        from peft import prepare_model_for_kbit_training

        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=gradient_checkpointing)
    elif gradient_checkpointing:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model.config.use_cache = False
    return model


def add_lora(model: Any, r: int, alpha: int, dropout: float, seed: int) -> Any:
    from peft import LoraConfig, get_peft_model

    torch.manual_seed(seed)
    cfg = LoraConfig(
        r=r, lora_alpha=alpha, lora_dropout=dropout, target_modules=TARGET_MODULES, bias="none", task_type="CAUSAL_LM"
    )
    return get_peft_model(model, cfg)


class LoraRecipe:
    def __init__(
        self,
        model: Any,
        train: list[dict[str, Any]],
        dev: list[dict[str, Any]],
        device: torch.device,
        batch_size: int,
        pad_id: int,
    ) -> None:
        self.model = model
        self.train, self.dev = train, dev
        self.device = device
        self.batch_size = batch_size
        self.pad_id = pad_id
        if not device.type == "cuda" and any(getattr(p, "quant_state", None) is not None for p in model.parameters()):
            raise RuntimeError("quantised weights on CPU")

    def _batch(self, examples: Sequence[dict[str, Any]]) -> dict[str, torch.Tensor]:
        n = max(len(e["input_ids"]) for e in examples)
        ids = [e["input_ids"] + [self.pad_id] * (n - len(e["input_ids"])) for e in examples]
        labels = [e["labels"] + [-100] * (n - len(e["labels"])) for e in examples]
        mask = [[1] * len(e["input_ids"]) + [0] * (n - len(e["input_ids"])) for e in examples]
        t = {"input_ids": ids, "labels": labels, "attention_mask": mask}
        return {k: torch.tensor(v, device=self.device) for k, v in t.items()}

    def param_groups(self, cfg: TrainConfig) -> list[dict[str, Any]]:
        return [{"params": [p for p in self.model.parameters() if p.requires_grad], "lr": cfg.lr}]

    def train_batches(self, epoch: int, rng: random.Random) -> list[list[dict[str, Any]]]:
        order = list(self.train)
        rng.shuffle(order)
        return [order[i : i + self.batch_size] for i in range(0, len(order), self.batch_size)]

    def loss(self, batch: Sequence[dict[str, Any]]) -> torch.Tensor:
        return self.model(**self._batch(batch)).loss

    def val_batches(self) -> list[list[dict[str, Any]]]:
        return [self.dev[i : i + self.batch_size] for i in range(0, len(self.dev), self.batch_size)]

    def predict_dev(self) -> dict[str, dict[str, Any]]:
        raise RuntimeError("A08 selects on Dev loss; Dev generation runs after merging, through vLLM")

    def checkpoint_state(self) -> dict[str, Any]:
        from peft import get_peft_model_state_dict

        return {k: v.detach().cpu() for k, v in get_peft_model_state_dict(self.model).items()}

    def load_checkpoint_state(self, state: dict[str, Any]) -> None:
        from peft import set_peft_model_state_dict

        set_peft_model_state_dict(self.model, state)

    def preflight_step(self) -> Any:
        longest = sorted(self.train, key=lambda e: -len(e["input_ids"]))[: self.batch_size]

        def step() -> None:
            self.model.train()
            self.model.zero_grad(set_to_none=True)
            self.loss(longest).backward()
            self.model.zero_grad(set_to_none=True)

        return step


def merge_adapter(
    base_path: str | Path,
    adapter_state: dict[str, Any],
    lora: dict[str, Any],
    out_dir: Path,
    random_init_overrides: dict[str, Any] | None = None,
    seed: int | None = None,
) -> dict[str, str]:
    """BF16 base + selected adapter -> merged weights in ``out_dir`` (safetensors + tokenizer files), and the
    ``sha256:`` pins of every file for the baseline vLLM config."""
    import shutil

    from peft import set_peft_model_state_dict
    from se363_nlp_core.io import sha256_file

    if random_init_overrides is not None:  # smoke: re-create the same random base as in training
        torch.manual_seed(int(seed or 0))
    base = load_base(base_path, "none", torch.device("cpu"), False, random_init_overrides)
    model = add_lora(base, int(lora["r"]), int(lora["alpha"]), 0.0, 0)
    set_peft_model_state_dict(model, adapter_state)
    merged = model.merge_and_unload()
    merged = merged.to(torch.bfloat16)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError(out_dir)
    merged.save_pretrained(out_dir, safe_serialization=True)
    for name in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "generation_config.json"):
        src = Path(base_path) / name
        if src.exists():
            shutil.copy2(src, out_dir / name)
    return {p.name: f"sha256:{sha256_file(p)}" for p in sorted(out_dir.iterdir()) if p.is_file()}
