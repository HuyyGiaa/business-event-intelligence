"""One training loop for every supervised model of Experiment A (BiLSTM-CRF, PhoBERT/XLM-R taggers, GLiNER).

A *recipe* supplies the model, its batches, its loss and its Dev predictions; this module owns the
optimisation: AdamW with linear warm-up/decay, gradient accumulation, gradient clipping, BF16 autocast on
CUDA, per-epoch Dev evaluation with the eval-v3 evaluator (model selection on Dev strict micro F1), early
stopping, and resumable checkpoints (``checkpoints/last.pt`` after every epoch, ``checkpoints/best.pt`` at
each improvement). Every value written to the history is measured during the run."""

from __future__ import annotations

import math
import random
import time
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import torch
from torch import nn

from se363_experiment_a import gpu
from se363_experiment_a.evaluation import PRIMARY_METRIC, headline
from se363_experiment_a.runs import Run


@dataclass(frozen=True)
class TrainConfig:
    epochs: int
    batch_size: int
    grad_accum: int
    lr: float
    seed: int
    head_lr: float | None = None
    weight_decay: float = 0.01
    warmup_ratio: float = 0.1
    max_grad_norm: float = 1.0
    bf16: bool = True
    gradient_checkpointing: bool = False
    patience: int = 3
    min_delta: float = 0.0
    log_every_steps: int = 20
    max_steps: int | None = None  # smoke tests only: stop after this many optimiser steps
    selection: str = "dev_strict_micro_f1"  # or "val_loss" (A08: generation on Dev only once, at the end)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> TrainConfig:
        fields = {f for f in cls.__dataclass_fields__}
        unknown = set(d) - fields
        if unknown:
            raise ValueError(f"unknown training keys: {sorted(unknown)}")
        return cls(**dict(d))


class Recipe(Protocol):
    model: nn.Module

    def param_groups(self, cfg: TrainConfig) -> list[dict[str, Any]]: ...

    def train_batches(self, epoch: int, rng: random.Random) -> list[Any]: ...

    def loss(self, batch: Any) -> torch.Tensor: ...

    def val_batches(self) -> Iterable[Any]: ...

    def predict_dev(self) -> dict[str, dict[str, Any]]: ...


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def linear_schedule(optimizer: torch.optim.Optimizer, warmup: int, total: int) -> torch.optim.lr_scheduler.LambdaLR:
    def factor(step: int) -> float:
        if step < warmup:
            return (step + 1) / max(1, warmup)
        return max(0.0, (total - step) / max(1, total - warmup))

    return torch.optim.lr_scheduler.LambdaLR(optimizer, factor)


def _rng_state() -> dict[str, Any]:
    state = {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state()}
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    return state


def _set_rng_state(state: Mapping[str, Any]) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch"])
    if "cuda" in state and torch.cuda.is_available():
        torch.cuda.set_rng_state_all(state["cuda"])


class Trainer:
    def __init__(
        self,
        recipe: Recipe,
        cfg: TrainConfig,
        run: Run,
        device: torch.device,
        evaluate_fn: Any,
        select: str = PRIMARY_METRIC,
    ) -> None:
        self.recipe = recipe
        self.cfg = cfg
        self.run = run
        self.device = device
        self.evaluate_fn = evaluate_fn  # predictions -> eval-v3 metrics dict
        self.select = select
        self.history: list[dict[str, Any]] = []
        self.best: dict[str, Any] = {"epoch": None, "score": -math.inf, "global_step": None}
        self.epoch = 0
        self.global_step = 0
        self.bad_epochs = 0
        self.elapsed = 0.0

    # ------------------------------------------------------------------ checkpoints
    @property
    def ckpt_dir(self) -> Path:
        return self.run.dir / "checkpoints"

    def _model_state(self) -> dict[str, Any]:
        hook = getattr(self.recipe, "checkpoint_state", None)
        return hook() if hook else self.recipe.model.state_dict()

    def _load_model_state(self, state: dict[str, Any]) -> None:
        hook = getattr(self.recipe, "load_checkpoint_state", None)
        if hook:
            hook(state)
        else:
            self.recipe.model.load_state_dict(state)

    def _state(self) -> dict[str, Any]:
        return {
            "model": self._model_state(),
            "optimizer": self.optimizer.state_dict(),
            "scheduler": self.scheduler.state_dict(),
            "rng": _rng_state(),
            "epoch": self.epoch,
            "global_step": self.global_step,
            "history": self.history,
            "best": self.best,
            "bad_epochs": self.bad_epochs,
            "elapsed": self.elapsed,
            "train_config": asdict(self.cfg),
        }

    def save(self, name: str) -> Path:
        path = self.ckpt_dir / name
        tmp = path.with_suffix(".tmp")
        torch.save(
            self._state()
            if name == "last.pt"
            else {"model": self._model_state(), "epoch": self.epoch, "best": self.best},
            tmp,
        )
        tmp.replace(path)  # atomic: an interruption never leaves a half-written checkpoint
        return path

    def try_resume(self) -> bool:
        path = self.ckpt_dir / "last.pt"
        if not path.exists():
            return False
        state = torch.load(path, map_location=self.device, weights_only=False)
        if state["train_config"] != asdict(self.cfg):
            raise ValueError("resume refused: training configuration differs from the checkpoint")
        self._load_model_state(state["model"])
        self.optimizer.load_state_dict(state["optimizer"])
        self.scheduler.load_state_dict(state["scheduler"])
        _set_rng_state(state["rng"])
        self.epoch, self.global_step = state["epoch"], state["global_step"]
        self.history, self.best = state["history"], state["best"]
        self.bad_epochs, self.elapsed = state["bad_epochs"], state["elapsed"]
        return True

    # ------------------------------------------------------------------ evaluation
    @torch.no_grad()
    def validation_loss(self) -> float:
        model = self.recipe.model
        model.eval()
        total, n = 0.0, 0
        for batch in self.recipe.val_batches():
            with gpu.autocast(self.device, self.cfg.bf16):
                loss = self.recipe.loss(batch)
            total += float(loss)
            n += 1
        return total / max(1, n)

    def evaluate_dev(self) -> dict[str, Any]:
        self.recipe.model.eval()
        with torch.no_grad(), gpu.autocast(self.device, self.cfg.bf16):
            predictions = self.recipe.predict_dev()
        metrics = self.evaluate_fn(predictions)
        return {"metrics": metrics, "predictions": predictions}

    # ------------------------------------------------------------------ loop
    def fit(self, resume: bool = False) -> dict[str, Any]:
        cfg = self.cfg
        seed_everything(cfg.seed)
        model = self.recipe.model
        self.optimizer = torch.optim.AdamW(self.recipe.param_groups(cfg), lr=cfg.lr, weight_decay=cfg.weight_decay)
        steps_per_epoch = math.ceil(len(self.recipe.train_batches(0, random.Random(cfg.seed))) / cfg.grad_accum)
        total = (
            steps_per_epoch * cfg.epochs if cfg.max_steps is None else min(cfg.max_steps, steps_per_epoch * cfg.epochs)
        )
        warmup = int(cfg.warmup_ratio * total)
        self.scheduler = linear_schedule(self.optimizer, warmup, total)
        resumed = self.try_resume() if resume else False
        gpu.reset_peak(self.device)
        stopped_early = False
        while self.epoch < cfg.epochs:
            if self.bad_epochs >= cfg.patience:
                stopped_early = True
                break
            if cfg.max_steps is not None and self.global_step >= cfg.max_steps:
                break
            epoch = self.epoch + 1
            model.train()
            started = time.perf_counter()
            batches = self.recipe.train_batches(epoch, random.Random(cfg.seed + 7919 * epoch))
            running, count = 0.0, 0
            self.optimizer.zero_grad(set_to_none=True)
            for k, batch in enumerate(batches):
                with gpu.autocast(self.device, cfg.bf16):
                    loss = self.recipe.loss(batch)
                if not torch.isfinite(loss):
                    raise FloatingPointError(f"non-finite loss at epoch {epoch} batch {k}")
                (loss / cfg.grad_accum).backward()
                running += float(loss.detach())
                count += 1
                last = k == len(batches) - 1
                if (k + 1) % cfg.grad_accum == 0 or last:
                    grad_norm = nn.utils.clip_grad_norm_(model.parameters(), cfg.max_grad_norm)
                    self.optimizer.step()
                    self.scheduler.step()
                    self.optimizer.zero_grad(set_to_none=True)
                    self.global_step += 1
                    if self.global_step % cfg.log_every_steps == 0 or last:
                        self.run.append_jsonl(
                            "logs/train_steps.jsonl",
                            {
                                "epoch": epoch,
                                "global_step": self.global_step,
                                "train_loss": round(running / count, 6),
                                "lr": [g["lr"] for g in self.optimizer.param_groups],
                                "grad_norm": round(float(grad_norm), 4),
                            },
                        )
                    if cfg.max_steps is not None and self.global_step >= cfg.max_steps:
                        break
            train_seconds = time.perf_counter() - started
            val_loss = self.validation_loss()
            ev_started = time.perf_counter()
            if cfg.selection == "val_loss":
                head = dict.fromkeys(
                    (
                        "strict_micro_precision",
                        "strict_micro_recall",
                        "strict_micro_f1",
                        "strict_macro_f1",
                        "overlap_micro_f1",
                    )
                )
                score = -val_loss
            else:
                head = headline(self.evaluate_dev()["metrics"])
                score = head[self.select]
            eval_seconds = time.perf_counter() - ev_started
            self.elapsed += train_seconds + eval_seconds
            self.epoch = epoch
            improved = score > self.best["score"] + cfg.min_delta
            row = {
                "epoch": epoch,
                "global_step": self.global_step,
                "train_loss": round(running / max(1, count), 6),
                "val_loss": round(val_loss, 6),
                "val_strict_micro_precision": head["strict_micro_precision"],
                "val_strict_micro_recall": head["strict_micro_recall"],
                "val_strict_micro_f1": head["strict_micro_f1"],
                "val_strict_macro_f1": head["strict_macro_f1"],
                "val_overlap_micro_f1": head["overlap_micro_f1"],
                "lr_end_of_epoch": [g["lr"] for g in self.optimizer.param_groups],
                "train_seconds": round(train_seconds, 3),
                "eval_seconds": round(eval_seconds, 3),
                "improved": improved,
                **gpu.peak_memory(self.device),
            }
            self.history.append(row)
            self.run.append_jsonl("metrics/training_history.jsonl", row)
            if improved:
                self.best = {
                    "epoch": epoch,
                    "score": score,
                    "global_step": self.global_step,
                    "metric": "negative_val_loss" if cfg.selection == "val_loss" else self.select,
                }
                self.bad_epochs = 0
                self.save("best.pt")
            else:
                self.bad_epochs += 1
            self.save("last.pt")
        if self.bad_epochs >= cfg.patience and self.epoch < cfg.epochs:
            stopped_early = True
        # Restore the selected checkpoint for the final Dev predictions.
        best_path = self.ckpt_dir / "best.pt"
        if best_path.exists():
            self._load_model_state(torch.load(best_path, map_location=self.device, weights_only=False)["model"])
        summary = {
            "epochs_run": self.epoch,
            "global_steps": self.global_step,
            "best_epoch": self.best["epoch"],
            "best_checkpoint": "checkpoints/best.pt" if best_path.exists() else None,
            "best_dev_score": self.best["score"] if self.best["epoch"] else None,
            "selection_metric": "negative_val_loss" if cfg.selection == "val_loss" else self.select,
            "early_stopping": {"patience": cfg.patience, "stopped_early": stopped_early, "bad_epochs": self.bad_epochs},
            "resumed": resumed,
            "training_seconds_measured": round(self.elapsed, 3),
            **gpu.peak_memory(self.device),
            **gpu.parameter_counts(self.recipe.model),
            "max_steps_cap": cfg.max_steps,
        }
        self.run.write_json("metrics/training_summary.json", summary)
        return summary
