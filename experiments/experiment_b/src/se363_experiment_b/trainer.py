"""Training loop of B05/B06: Experiment A's optimisation (AdamW, linear warm-up/decay, gradient accumulation
and clipping, BF16 autocast, atomic ``last.pt``/``best.pt``, resume) with three changes:

* model selection and early stopping on the loss of **inner-val** (a grouped part of Train), never Dev;
* the :class:`~se363_experiment_b.budget.EpochGuard` is asked before every new epoch, and a refusal ends
  training cleanly (recorded as ``stopped_by_budget``), keeping the best checkpoint so far;
* validation time is measured and logged (Experiment A logged ``eval_seconds = 0`` for A08 because the
  validation loss was computed before its timer started).

``mode = "refit"`` trains a fixed number of epochs (the inner run's best epoch) on all of Train without a
validation set; the last epoch is the selected checkpoint."""

from __future__ import annotations

import math
import random
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import torch
from se363_experiment_a import gpu
from se363_experiment_a.runs import Run
from se363_experiment_a.training import _rng_state, _set_rng_state, linear_schedule, seed_everything
from torch import nn

from se363_experiment_b.budget import EpochGuard


@dataclass(frozen=True)
class TrainConfig:
    epochs: int
    batch_size: int
    grad_accum: int
    lr: float
    seed: int
    patience: int
    selection: str = "val_loss"
    weight_decay: float = 0.0
    warmup_ratio: float = 0.05
    max_grad_norm: float = 1.0
    bf16: bool = True
    gradient_checkpointing: bool = True
    min_delta: float = 0.0
    log_every_steps: int = 10
    max_steps: int | None = None
    batch_tokens: int | None = None  # B05: token budget per batch (dynamic padding)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TrainConfig:
        unknown = set(d) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown training keys: {sorted(unknown)}")
        return cls(**d)


class BudgetedTrainer:
    def __init__(
        self,
        recipe: Any,
        cfg: TrainConfig,
        run: Run,
        device: torch.device,
        guard: EpochGuard,
        phase: str,
        mode: str = "inner",
        epochs: int | None = None,
    ) -> None:
        if mode not in ("inner", "refit"):
            raise ValueError(mode)
        self.recipe, self.cfg, self.run, self.device, self.guard = recipe, cfg, run, device, guard
        self.phase, self.mode = phase, mode
        self.epochs = epochs or cfg.epochs
        self.history: list[dict[str, Any]] = []
        self.best: dict[str, Any] = {"epoch": None, "score": -math.inf, "global_step": None}
        self.epoch = self.global_step = self.bad_epochs = 0
        self.elapsed = 0.0
        self.stopped_by_budget: dict[str, Any] | None = None

    @property
    def ckpt_dir(self) -> Path:
        return self.run.dir / "checkpoints" / self.phase

    def _model_state(self) -> dict[str, Any]:
        return self.recipe.checkpoint_state()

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
            "mode": self.mode,
            "epochs": self.epochs,
            "stopped_by_budget": self.stopped_by_budget,
        }

    def save(self, name: str) -> Path:
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        path = self.ckpt_dir / name
        tmp = path.with_suffix(".tmp")
        payload = (
            self._state()
            if name == "last.pt"
            else {"model": self._model_state(), "epoch": self.epoch, "best": self.best}
        )
        torch.save(payload, tmp)
        tmp.replace(path)
        return path

    def try_resume(self) -> bool:
        path = self.ckpt_dir / "last.pt"
        if not path.exists():
            return False
        state = torch.load(path, map_location=self.device, weights_only=False)
        if state["train_config"] != asdict(self.cfg) or state["mode"] != self.mode or state["epochs"] != self.epochs:
            raise ValueError("resume refused: training configuration differs from the checkpoint")
        self.recipe.load_checkpoint_state(state["model"])
        self.optimizer.load_state_dict(state["optimizer"])
        self.scheduler.load_state_dict(state["scheduler"])
        _set_rng_state(state["rng"])
        self.epoch, self.global_step = state["epoch"], state["global_step"]
        self.history, self.best = state["history"], state["best"]
        self.bad_epochs, self.elapsed = state["bad_epochs"], state["elapsed"]
        self.stopped_by_budget = state.get("stopped_by_budget")
        return True

    @torch.no_grad()
    def validation_loss(self) -> float:
        self.recipe.model.eval()
        total, n = 0.0, 0
        for batch in self.recipe.val_batches():
            with gpu.autocast(self.device, self.cfg.bf16):
                total += float(self.recipe.loss(batch)) * self.recipe.batch_weight(batch)
            n += self.recipe.batch_weight(batch)
        return total / max(1, n)

    def fit(self, resume: bool = False) -> dict[str, Any]:
        cfg = self.cfg
        seed_everything(cfg.seed)
        model = self.recipe.model
        self.optimizer = torch.optim.AdamW(self.recipe.param_groups(cfg), lr=cfg.lr, weight_decay=cfg.weight_decay)
        steps_per_epoch = math.ceil(len(self.recipe.train_batches(0, random.Random(cfg.seed))) / cfg.grad_accum)
        total = (
            steps_per_epoch * self.epochs
            if cfg.max_steps is None
            else min(cfg.max_steps, steps_per_epoch * self.epochs)
        )
        self.scheduler = linear_schedule(self.optimizer, int(cfg.warmup_ratio * total), total)
        resumed = self.try_resume() if resume else False
        gpu.reset_peak(self.device)
        stopped_early = False
        while self.epoch < self.epochs and self.stopped_by_budget is None:
            if self.mode == "inner" and self.bad_epochs >= cfg.patience:
                stopped_early = True
                break
            if cfg.max_steps is not None and self.global_step >= cfg.max_steps:
                break
            epoch = self.epoch + 1
            measured = [h["train_seconds"] + h["val_seconds"] for h in self.history]
            decision = self.guard.check(self.phase, epoch, measured, refit=self.mode == "refit")
            self.run.append_jsonl(
                "logs/budget_guard.jsonl", {"allowed": decision.allowed, "reason": decision.reason, **decision.detail}
            )
            if not decision.allowed:
                self.stopped_by_budget = {"before_epoch": epoch, "reason": decision.reason}
                self.save("last.pt")
                break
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
                            f"logs/train_steps_{self.phase}.jsonl",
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
            v0 = time.perf_counter()
            val_loss = self.validation_loss() if self.mode == "inner" else None
            val_seconds = time.perf_counter() - v0
            self.elapsed += train_seconds + val_seconds
            self.epoch = epoch
            score = -val_loss if val_loss is not None else float(epoch)
            improved = score > self.best["score"] + cfg.min_delta
            row = {
                "phase": self.phase,
                "epoch": epoch,
                "global_step": self.global_step,
                "train_loss": round(running / max(1, count), 6),
                "val_loss": None if val_loss is None else round(val_loss, 6),
                "lr_end_of_epoch": [g["lr"] for g in self.optimizer.param_groups],
                "train_seconds": round(train_seconds, 3),
                "val_seconds": round(val_seconds, 3),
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
                    "metric": "negative_inner_val_loss" if self.mode == "inner" else "last_epoch",
                }
                self.bad_epochs = 0
                self.save("best.pt")
            else:
                self.bad_epochs += 1
            self.save("last.pt")
        if self.mode == "inner" and self.bad_epochs >= cfg.patience and self.epoch < self.epochs:
            stopped_early = True
        best_path = self.ckpt_dir / "best.pt"
        if best_path.exists():
            self.recipe.load_checkpoint_state(
                torch.load(best_path, map_location=self.device, weights_only=False)["model"]
            )
        return {
            "phase": self.phase,
            "mode": self.mode,
            "epochs_planned": self.epochs,
            "epochs_run": self.epoch,
            "global_steps": self.global_step,
            "steps_per_epoch": steps_per_epoch,
            "best_epoch": self.best["epoch"],
            "best_score": self.best["score"] if self.best["epoch"] else None,
            "selection_metric": self.best.get("metric"),
            "early_stopping": {"patience": cfg.patience, "stopped_early": stopped_early, "bad_epochs": self.bad_epochs},
            "stopped_by_budget": self.stopped_by_budget,
            "completed": self.stopped_by_budget is None and (self.mode == "inner" or self.epoch == self.epochs),
            "resumed": resumed,
            "training_seconds_measured": round(self.elapsed, 3),
            "epoch_seconds": [round(h["train_seconds"] + h["val_seconds"], 3) for h in self.history],
            **gpu.peak_memory(self.device),
            **gpu.parameter_counts(self.recipe.model),
        }
