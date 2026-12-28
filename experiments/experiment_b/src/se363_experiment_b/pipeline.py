"""End-to-end runs of Experiment B (one run directory per experiment and profile).

* ``run_prompting``: B01-B04, B07 on inner-val (preflight of JSON validity, coverage and budget) and Dev.
* ``run_vit5``: B05 GPU preflight (4,096 full document, else 2,048/128), inner run with early stopping on
  inner-val loss, budget-gated refit on all of Train, export, generation (inner-val diagnostic + Dev).
* ``run_qwen_sft``: the same for B06; generation through vLLM with the LoRA adapter in the vLLM environment.

B05/B06 Dev predictions are written but **not scored on the instance**: the official pair (both refit or
both inner-train, owner rule 6) is decided locally by ``se363-exp-b score-sft-pair`` from completion status
alone, before any Dev score of B05/B06 is computed."""

from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from se363_experiment_a.data import repo_root
from se363_experiment_a.runs import Run

from se363_experiment_b import config as config_mod
from se363_experiment_b import data as data_mod
from se363_experiment_b.budget import EpochGuard
from se363_experiment_b.evaluate import headline, score
from se363_experiment_b.runs import create_run

SUMMARY = "metrics/summary.json"


@dataclass
class Ctx:
    root: Path
    cfg: dict[str, Any]
    data: data_mod.DataB
    ev: Any
    run: Run
    device: Any = None
    notes: list[str] = field(default_factory=list)

    @property
    def profile(self) -> str:
        return self.cfg["_meta"]["profile"]

    @property
    def eid(self) -> str:
        return self.cfg["experiment"]["id"]

    def log(self, msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {self.eid} {msg}"
        print(line, flush=True)
        with self.run.path("logs/run.log").open("a", encoding="utf-8") as h:
            h.write(line + "\n")

    def ids(self, split: str) -> list[str]:
        ids = self.data.ids(split)
        d = self.cfg.get("data", {})
        limit = d.get("limit_train") if split in ("inner_train", "train") else d.get("limit_eval")
        return ids if limit is None else ids[: int(limit)]


def start(experiment_id: str, profile: str) -> Ctx:
    from se363_experiment_b.runner import b0_config

    root = repo_root()
    cfg = config_mod.load(experiment_id, profile)
    data = data_mod.load(cfg.get("data", {}).get("source", "auto"), root)
    ev = b0_config(root).evaluation
    kind = "full" if profile == "full" else profile
    resume_id = os.environ.get("SE363_RESUME_RUN_ID")
    info = {
        **data.dataset.describe(),
        "inner_train_articles": len(data.inner_train),
        "inner_val_articles": len(data.inner_val),
        "inner_split_sha256": data.inner_manifest["inner_val_ids_sha256"],
        "evaluation_version": ev.version,
    }
    run = create_run(root, cfg, kind, run_id=resume_id, resume=bool(resume_id), dataset=info)
    if run.manifest["status"] == "created":
        run.set_status("running")
    return Ctx(root, cfg, data, ev, run)


def device(ctx: Ctx) -> Any:
    from se363_experiment_a import gpu

    hw = ctx.cfg.get("hardware", {})
    ctx.device = gpu.resolve_device(
        hw.get("device", "cuda"), allow_cpu=ctx.profile == "smoke" and hw.get("allow_cpu", False)
    )
    ctx.run.write_json("logs/device.json", gpu.device_report(ctx.device))
    return ctx.device


def evaluate_split(ctx: Ctx, split: str, predictions: Sequence[Mapping[str, Any]], tag: str = "") -> dict[str, Any]:
    ids = [p["article_id"] for p in predictions]
    metrics, rows, errors = score(predictions, ctx.data.dataset, ids, ctx.ev)
    name = f"{tag}{split}"
    ctx.run.write_json(
        f"metrics/{name}_metrics.json", {"evaluation_version": ctx.ev.version, "split": split, **metrics}
    )
    ctx.run.write_jsonl(f"metrics/{name}_article_metrics.jsonl", rows)
    ctx.run.write_jsonl(f"predictions/{name}_error_records.jsonl", errors)
    return headline(metrics)


def write_predictions(ctx: Ctx, name: str, predictions: Sequence[Mapping[str, Any]]) -> None:
    ctx.run.write_jsonl(f"predictions/{name}_predictions.jsonl", predictions)


def gpu_cost(ctx: Ctx, seconds: float | None) -> float | None:
    price = ctx.cfg.get("hardware", {}).get("gpu_hourly_usd")
    on_gpu = ctx.device is not None and getattr(ctx.device, "type", "cpu") == "cuda"
    if seconds is None or not price or not (on_gpu or ctx.cfg.get("inference", {}).get("backend") == "vllm"):
        return None
    return round(seconds / 3600 * float(price), 4)


def finish(ctx: Ctx, summary: dict[str, Any]) -> dict[str, Any]:
    status = "completed" if ctx.profile == "full" else "smoke_completed"
    summary = {
        "experiment_id": ctx.eid,
        "experiment_name": ctx.cfg["experiment"]["name"],
        "display_name": ctx.cfg["experiment"].get("display_name"),
        "run_id": ctx.run.manifest["run_id"],
        "profile": ctx.profile,
        "status": status,
        "evaluation_version": ctx.ev.version,
        "reference_note": (
            "owner-annotated reference (initial labels LLM-assisted; all 1,150 articles reviewed and corrected by the "
            "project owner, owner attestation 2026-12-28); single annotator, no inter-annotator agreement measured"
        ),
        **summary,
    }
    if status == "smoke_completed":
        summary["warning"] = "smoke test (tiny subset and/or no real model): NOT an experimental result"
    ctx.run.write_json(SUMMARY, summary)
    ctx.run.close(status)
    ctx.run.package()
    return summary


def fail(ctx: Ctx, exc: BaseException) -> None:
    ctx.run.close("failed", error=f"{type(exc).__name__}: {exc}")


# ----------------------------------------------------------------------------------------- prompting


def qwen_counter(root: Path, cfg: Mapping[str, Any]) -> Any:
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(root / cfg["model"]["path"]))
    return lambda text: len(tok(text, add_special_tokens=False)["input_ids"])


def method_inputs(ctx: Ctx, split: str) -> Any:
    from se363_experiment_b import prompting
    from se363_experiment_b.runner import MethodInputs
    from se363_experiment_b.targets import article_target

    variant = ctx.cfg["method"]["variant"]
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    ds = ctx.data.dataset
    if variant == "zero_shot":
        return MethodInputs(variant, system)
    if variant in ("fewshot_fixed", "fewshot_retrieval"):
        demos = data_mod.read_asset(data_mod.DEMOS, ctx.root)
        ids = ctx.ids(split)
        if variant == "fewshot_fixed":
            chosen = {a: demos["b02_fixed"]["demos"] for a in ids}
        else:
            table = demos["b03_retrieval"][split]
            chosen = {a: table[a]["demos"] for a in ids}
        turns = {
            a: [prompting.demo_turn(ds.articles[d], article_target(ds.references[d])) for d in chosen[a]] for a in ids
        }
        for a, demo_ids in chosen.items():
            if a in demo_ids:
                raise ValueError(f"{a} is its own demonstration")
        return MethodInputs(variant, system, demos=turns)
    if variant == "ner_assisted":
        if split != "dev":
            raise ValueError("B04 runs on Dev only (no A06 predictions on Train, D3)")
        cands = data_mod.read_asset(data_mod.NER_CANDIDATES, ctx.root)["articles"]
        return MethodInputs(variant, system, candidates=cands, hint=prompting.B04_HINT.read_text(encoding="utf-8"))
    if variant == "evidence_first":
        return MethodInputs(
            variant,
            prompting.B07_PASS1.read_text(encoding="utf-8"),
            pass2_system=prompting.B07_PASS2.read_text(encoding="utf-8"),
            pass2_template=prompting.B07_CANDIDATES.read_text(encoding="utf-8"),
        )
    raise ValueError(variant)


def make_backend(ctx: Ctx, config: Any, lora_dir: Path | None = None) -> Any:
    if ctx.cfg.get("inference", {}).get("backend") == "scripted":
        from se363_experiment_b.backends import ScriptedBackend

        return ScriptedBackend(qwen_counter(ctx.root, ctx.cfg), config.runtime.n_ctx)
    from se363_experiment_b.backends import BVllmBackend

    return BVllmBackend(config, lora_dir=lora_dir)


def run_prompting(ctx: Ctx) -> dict[str, Any]:
    from se363_experiment_b.runner import b0_plans, derived_config, run_method

    overrides = dict(ctx.cfg.get("baseline_overrides", {}))
    overrides.setdefault("runtime", {})
    overrides["runtime"] = {**overrides["runtime"], "seed": int(ctx.cfg["inference"]["seed"])}
    config = derived_config(ctx.root, ctx.run.dir / "inputs", overrides, f"{ctx.eid}-{ctx.run.manifest['run_id']}")
    t0 = time.perf_counter()
    backend = make_backend(ctx, config)
    load_s = round(time.perf_counter() - t0, 3)
    count = backend.count_tokens
    results: dict[str, Any] = {
        "engine": backend.metadata() if hasattr(backend, "metadata") else {},
        "engine_load_seconds": load_s,
        "splits": {},
    }
    for split in ctx.cfg["data"]["eval_splits"]:
        ids = ctx.ids(split)
        articles = [ctx.data.dataset.articles[a] for a in ids]
        plans = b0_plans(ctx.root, articles, count)
        inputs = method_inputs(ctx, split)
        out = run_method(
            backend,
            config,
            inputs,
            articles,
            plans,
            ctx.run.path(f"predictions/{split}_raw_outputs.jsonl"),
            ctx.run.manifest["run_id"],
            log=ctx.log,
        )
        write_predictions(ctx, split, out["predictions"])
        if out["pass1_diagnostics"]:
            ctx.run.write_jsonl(f"metrics/{split}_b07_pass1_diagnostics.jsonl", out["pass1_diagnostics"])
        rows = out["rows"]
        gen_s = sum(t["seconds"] for t in out["timing"].values())
        tokens = {
            "prompt": sum(r.get("prompt_tokens") or 0 for r in rows),
            "completion": sum(r.get("completion_tokens") or 0 for r in rows),
        }
        failures = {k: sum(1 for r in rows if r.get("finish_reason") == k) for k in ("length", "error")}
        results["splits"][split] = {
            "articles": len(ids),
            "requests": len(rows),
            "timing": out["timing"],
            "tokens": tokens,
            "finish_reasons": failures,
            "generation_cost_usd": gpu_cost(ctx, gen_s),
            "metrics": evaluate_split(ctx, split, out["predictions"]),
        }
        ctx.log(f"{split}: {len(ids)} articles, {len(rows)} requests, {gen_s:.0f}s")
    return finish(ctx, {"method": ctx.cfg["method"], "baseline_fingerprint": config.inference_fingerprint(), **results})


# ----------------------------------------------------------------------------------------- shared SFT


def guard_for(ctx: Ctx, measured_epoch_minutes: float | None = None) -> EpochGuard:
    """Before the first epoch the guard assumes the configured worst case, or the throughput measured on the
    GPU (B05 preflight) x 1.2 when that is longer; after each epoch it uses the longest measured epoch."""
    b = ctx.cfg["budget"]
    worst = float(b["worst_epoch_minutes"])
    if measured_epoch_minutes is not None:
        worst = max(worst, 1.2 * float(measured_epoch_minutes))
    return EpochGuard(tail_minutes=b["tail_minutes"], worst_epoch_minutes=worst)


def budget_recheck(ctx: Ctx, guard: EpochGuard, epoch_minutes: float, source: str) -> dict[str, Any]:
    """Recomputed after the GPU measurement: how many epochs still fit before the instance deadline."""
    out: dict[str, Any] = {
        "source": source,
        "epoch_minutes": round(epoch_minutes, 2),
        "tail_minutes": guard.tail_s / 60,
        "deadline_utc": os.environ.get("SE363_DEADLINE_UTC"),
        "max_epochs_config": int(ctx.cfg["training"]["epochs"]),
    }
    if guard.deadline is not None:
        left_min = (guard.deadline - time.time()) / 60 - guard.tail_s / 60
        out["minutes_left_for_training"] = round(left_min, 1)
        out["epochs_that_fit"] = max(0, int(left_min // max(epoch_minutes * 1.05, 1e-6)))
        out["estimated_cost_to_deadline_usd"] = gpu_cost(ctx, max(0.0, guard.deadline - time.time()))
    ctx.run.write_json("metrics/budget_recheck.json", out)
    ctx.log(f"budget recheck: {out}")
    return out


def release_gpu(ctx: Ctx, *holders: Any) -> dict[str, Any]:
    """Free every training tensor before generation (A08 lesson: vLLM started while ~20 GiB were held)."""
    import torch

    for h in holders:
        for attr in ("model", "optimizer", "scheduler", "recipe"):
            if hasattr(h, attr):
                setattr(h, attr, None)
    gc.collect()
    out: dict[str, Any] = {"device": str(ctx.device)}
    if ctx.device is not None and ctx.device.type == "cuda":
        torch.cuda.empty_cache()
        out["allocated_gib"] = round(torch.cuda.memory_allocated() / 2**30, 3)
        out["reserved_gib"] = round(torch.cuda.memory_reserved() / 2**30, 3)
        if out["allocated_gib"] > 0.1:
            raise RuntimeError(f"GPU memory not released before generation: {out['allocated_gib']} GiB allocated")
    ctx.run.write_json("metrics/gpu_release_before_generation.json", out)
    return out


def refit_plan(ctx: Ctx, guard: EpochGuard, inner: Mapping[str, Any], n_inner: int, n_full: int) -> dict[str, Any]:
    """Refit on all of Train for ``best_epoch`` epochs, decided before any Dev generation: only when the inner
    run completed (not stopped by budget) and ``best_epoch`` full-size epochs + tail fit the deadline."""
    plan: dict[str, Any] = {"best_epoch": inner.get("best_epoch"), "inner_completed": inner.get("completed")}
    if not inner.get("best_epoch") or not inner.get("completed"):
        return {**plan, "refit": False, "reason": "inner run incomplete or no best epoch"}
    per_epoch = [s * n_full / max(1, n_inner) for s in inner["epoch_seconds"]]
    total = max(per_epoch) * int(inner["best_epoch"])
    decision = guard.check("refit_plan", 0, [total], refit=True)
    return {
        **plan,
        "refit": decision.allowed,
        "reason": decision.reason,
        "estimated_refit_seconds": round(total, 1),
        "epochs": int(inner["best_epoch"]),
    }


def pair_record(ctx: Ctx, refit: Mapping[str, Any], refit_summary: Mapping[str, Any] | None) -> dict[str, Any]:
    completed = bool(refit.get("refit") and refit_summary and refit_summary.get("completed"))
    return {
        "experiment_id": ctx.eid,
        "refit_planned": bool(refit.get("refit")),
        "refit_completed": completed,
        "refit_reason": refit.get("reason"),
        "variants_with_dev_predictions": ["inner"] + (["refit"] if completed else []),
        "rule": "official = refit for both B05 and B06 if both refits completed, else inner-train for both",
    }


# ----------------------------------------------------------------------------------------- B05 ViT5


def vit5_tokenizer(ctx: Ctx) -> Any:
    from se363_experiment_b import vit5_tokenizer as vt

    added = data_mod.read_asset(data_mod.VIT5_TOKENS, ctx.root)["added_characters"]
    mode = ctx.cfg.get("tokenizer", {}).get("added_token_ids", "new_rows")
    return vt.for_model(ctx.root / ctx.cfg["model"]["path"], added, mode)


def vit5_generate(
    dataset: Any, ids: Sequence[str], recipe: Any, tok: Any, window: int, overlap: int | None, gen: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Greedy generation per chunk, then the B0 post-processing (parse, dedup, cross-chunk merge, grounding).
    Shared by the Dev run and the frozen Test generation. Returns (raw rows, predictions)."""
    from se363_baseline.runner import build_predictions

    from se363_experiment_b import vit5_tokenizer as vt
    from se363_experiment_b.sft_data import vit5_examples

    exs, _ = vit5_examples(dataset, ids, tok, window, overlap, 0, with_targets=False)
    outs = recipe.generate(exs, int(gen["max_new_tokens"]), int(gen["batch_tokens"]))
    rows = []
    for ex, o in zip(exs, outs, strict=True):
        rows.append(
            {
                "task": "b0",
                "article_id": ex["article_id"],
                "chunk_index": ex["chunk_index"],
                "chunk_start": ex["chunk_start"],
                "chunk_end": ex["chunk_end"],
                "n_chunks": ex["n_chunks"],
                "raw_text": vt.decode(tok, o["ids"]),
                "finish_reason": "stop" if o["finished"] else "length",
                "error": None,
                "completion_tokens": len(o["ids"]),
            }
        )
    return rows, build_predictions([dataset.articles[a] for a in ids], rows, "b0")


def vit5_predict(
    ctx: Ctx, recipe: Any, tok: Any, ids: Sequence[str], window: int, overlap: int | None, name: str
) -> list[dict[str, Any]]:
    rows, preds = vit5_generate(ctx.data.dataset, ids, recipe, tok, window, overlap, ctx.cfg["generation"])
    ctx.run.write_jsonl(f"predictions/{name}_raw_outputs.jsonl", rows)
    return preds


def vit5_batch_ladder(configured: int, longest: int) -> list[int]:
    """Batch-token budgets tried in order (owner: reduce the budget before falling back): the configured one,
    halved down to the longest single example."""
    out, bt = [], max(configured, longest)
    while True:
        out.append(bt)
        if bt <= longest:
            return out
        bt = max(longest, bt // 2)


def vit5_preflight(ctx: Ctx, tok: Any, train_ids: Sequence[str], val_ids: Sequence[str]) -> dict[str, Any]:
    """D1 + owner rule: full document 4,096 first; for each input length try the batch-token ladder
    (memory = forward + backward + AdamW step on the heaviest real batches, bf16); gradient accumulation
    grows as the batch shrinks, so the tokens per optimizer step stay those of the configured budget. Fall
    back to 2,048/128 only when no budget passes (memory, finite loss, epoch time <= the preflight limit)."""
    import random as _r

    import torch
    from se363_experiment_a import gpu

    from se363_experiment_b.recipes.vit5_sft import Vit5Recipe, length_batches, load_model
    from se363_experiment_b.sft_data import vit5_examples

    inp, tr, b = ctx.cfg["input"], ctx.cfg["training"], ctx.cfg["budget"]
    base_bt, base_accum = int(tr["batch_tokens"]), int(tr["grad_accum"])
    attempts = []
    for window, overlap in ((int(inp["window"]), None), (int(inp["fallback_window"]), int(inp["fallback_overlap"]))):
        train_ex, train_rep = vit5_examples(
            ctx.data.dataset, train_ids, tok, window, overlap, int(inp["max_target_tokens"])
        )
        val_ex, val_rep = vit5_examples(ctx.data.dataset, val_ids, tok, window, overlap, int(inp["max_target_tokens"]))
        longest = max(len(e["source_ids"]) + len(e["target_ids"]) for e in train_ex)
        model = load_model(
            ctx.root / ctx.cfg["model"]["path"],
            tok.get_vocab_size(),
            tr["gradient_checkpointing"],
            ctx.cfg["model"].get("smoke_overrides"),
        )
        for batch_tokens in vit5_batch_ladder(base_bt, longest):
            accum = max(1, round(base_accum * base_bt / batch_tokens))
            recipe = Vit5Recipe(model, train_ex, val_ex, ctx.device, batch_tokens)
            attempt: dict[str, Any] = {
                "window": window,
                "overlap": overlap,
                "batch_tokens": batch_tokens,
                "grad_accum": accum,
                "train_examples": train_rep,
                "val_examples": val_rep,
            }
            ok = True
            try:
                heavy = recipe.heaviest_batches()
                attempt["probe_batches"] = {
                    k: {
                        "examples": len(v),
                        "max_source": max(len(e["source_ids"]) for e in v),
                        "max_target": max(len(e["target_ids"]) for e in v),
                    }
                    for k, v in heavy.items()
                }
                if ctx.device.type == "cuda":
                    attempt["memory"] = gpu.memory_probe(
                        recipe.preflight_step(bool(tr.get("bf16", True))),
                        ctx.device,
                        float(ctx.cfg["hardware"]["gpu_memory_budget_gib"]),
                    )
                else:
                    attempt["memory"] = {"measured": False, "note": "N/A: CPU smoke run"}
                batches = length_batches(train_ex, batch_tokens, None)
                sample = _r.Random(int(tr["seed"])).sample(
                    range(len(batches)), min(int(b["preflight_timing_batches"]), len(batches))
                )
                opt = torch.optim.AdamW(recipe.model.parameters(), lr=0.0, weight_decay=0.0)
                t0 = time.perf_counter()
                for i in sample:
                    with gpu.autocast(ctx.device, bool(tr.get("bf16", True))):
                        loss = recipe.loss([train_ex[j] for j in batches[i]])
                    if not torch.isfinite(loss):
                        raise FloatingPointError("non-finite loss in preflight")
                    loss.backward()
                    opt.step()
                    opt.zero_grad(set_to_none=True)
                if ctx.device.type == "cuda":
                    torch.cuda.synchronize()
                del opt
                per_batch = (time.perf_counter() - t0) / max(1, len(sample))
                val_batches = len(length_batches(val_ex, batch_tokens, None))
                est_min = per_batch * (len(batches) + val_batches / 3) / 60  # validation: forward only (~1/3)
                attempt.update(
                    seconds_per_batch=round(per_batch, 3),
                    batches_per_epoch=len(batches),
                    estimated_epoch_minutes=round(est_min, 2),
                )
                if est_min > float(b["preflight_max_epoch_minutes"]):
                    ok = False
                    attempt["failure"] = f"estimated epoch {est_min:.1f} min > {b['preflight_max_epoch_minutes']}"
            except Exception as exc:  # OOM, memory budget, non-finite loss: recorded, next budget / fallback
                ok, attempt["failure"] = False, f"{type(exc).__name__}: {exc}"
            attempts.append(attempt)
            recipe.model.zero_grad(set_to_none=True)
            del recipe
            gc.collect()
            if ctx.device.type == "cuda":
                torch.cuda.empty_cache()
            if ok:
                del model
                gc.collect()
                result = {
                    "selected": {
                        "window": window,
                        "overlap": overlap,
                        "batch_tokens": batch_tokens,
                        "grad_accum": accum,
                        "estimated_epoch_minutes": attempt["estimated_epoch_minutes"],
                    },
                    "fallback_used": overlap is not None,
                    "attempts": attempts,
                }
                ctx.run.write_json("metrics/gpu_preflight.json", result)
                return result
            if "epoch" in attempt.get("failure", ""):
                break  # smaller batches are slower: go to the fallback
        del model
        gc.collect()
        if ctx.device.type == "cuda":
            torch.cuda.empty_cache()
    ctx.run.write_json("metrics/gpu_preflight.json", {"selected": None, "attempts": attempts})
    raise RuntimeError("B05 preflight failed for 4,096 and for the 2,048/128 fallback")


def run_vit5(ctx: Ctx) -> dict[str, Any]:
    from se363_experiment_a.training import seed_everything

    from se363_experiment_b.recipes.vit5_sft import Vit5Recipe, load_model
    from se363_experiment_b.sft_data import vit5_examples
    from se363_experiment_b.trainer import BudgetedTrainer, TrainConfig

    device(ctx)
    tok = vit5_tokenizer(ctx)
    inp = ctx.cfg["input"]
    inner_ids, val_ids, full_ids = ctx.ids("inner_train"), ctx.ids("inner_val"), ctx.ids("train")
    pre = vit5_preflight(ctx, tok, inner_ids, val_ids)
    window, overlap, batch_tokens = (
        pre["selected"]["window"],
        pre["selected"]["overlap"],
        pre["selected"]["batch_tokens"],
    )
    tcfg = TrainConfig.from_dict(
        {**ctx.cfg["training"], "batch_tokens": batch_tokens, "grad_accum": pre["selected"]["grad_accum"]}
    )
    guard = guard_for(ctx, pre["selected"]["estimated_epoch_minutes"])
    budget_recheck(ctx, guard, pre["selected"]["estimated_epoch_minutes"], "B05 GPU preflight, inner-train batches")
    resume = bool(os.environ.get("SE363_RESUME_RUN_ID"))

    def build(ids: Sequence[str], val: Sequence[str]) -> Any:
        seed_everything(tcfg.seed)
        model = load_model(
            ctx.root / ctx.cfg["model"]["path"],
            tok.get_vocab_size(),
            tcfg.gradient_checkpointing,
            ctx.cfg["model"].get("smoke_overrides"),
        )
        tr, _ = vit5_examples(ctx.data.dataset, ids, tok, window, overlap, int(inp["max_target_tokens"]))
        va, _ = (
            vit5_examples(ctx.data.dataset, val, tok, window, overlap, int(inp["max_target_tokens"]))
            if val
            else ([], None)
        )
        return Vit5Recipe(model, tr, va, ctx.device, batch_tokens)

    recipe = build(inner_ids, val_ids)
    inner = BudgetedTrainer(recipe, tcfg, ctx.run, ctx.device, guard, "inner").fit(resume)
    ctx.run.write_json("metrics/training_summary_inner.json", inner)
    export = {"inner": export_vit5(ctx, recipe, tok, "inner", inner, len(inner_ids))}
    inner_state = recipe.checkpoint_state()  # selected inner-train weights (CPU copy) for generation later
    # Refit is decided from budget and best epoch only, before any Dev generation.
    refit = refit_plan(ctx, guard, inner, len(inner_ids), len(full_ids))
    ctx.run.write_json("metrics/refit_decision.json", refit)
    refit_summary = None
    preds = {}
    if refit["refit"]:
        recipe = build(full_ids, [])
        refit_summary = BudgetedTrainer(
            recipe, tcfg, ctx.run, ctx.device, guard, "refit", "refit", epochs=refit["epochs"]
        ).fit(resume)
        ctx.run.write_json("metrics/training_summary_refit.json", refit_summary)
        if refit_summary["completed"]:
            export["refit"] = export_vit5(ctx, recipe, tok, "refit", refit_summary, len(full_ids))
            preds["refit_dev"] = vit5_predict(ctx, recipe, tok, ctx.ids("dev"), window, overlap, "refit_dev")
    recipe.load_checkpoint_state(inner_state)
    preds["inner_inner_val"] = vit5_predict(ctx, recipe, tok, val_ids, window, overlap, "inner_inner_val")
    preds["inner_dev"] = vit5_predict(ctx, recipe, tok, ctx.ids("dev"), window, overlap, "inner_dev")
    for name, p in preds.items():
        write_predictions(ctx, name, p)
    verification = verify_artifacts(ctx, export, int(ctx.cfg.get("verification", {}).get("dev_articles", 3)))
    inner_val_metrics = evaluate_split(ctx, "inner_val", preds["inner_inner_val"], tag="diagnostic_")
    pair = pair_record(ctx, refit, refit_summary)
    ctx.run.write_json("metrics/sft_pair_status.json", pair)
    return finish(
        ctx,
        {
            "input": pre["selected"],
            "fallback_used": pre["fallback_used"],
            "training_inner": inner,
            "refit": refit,
            "training_refit": refit_summary,
            "export": export,
            "artifact_verification": verification,
            "pair_status": pair,
            "inner_val_diagnostic_metrics": inner_val_metrics,
            "budget_guard": guard.log,
            "training_cost_usd": gpu_cost(
                ctx, inner["training_seconds_measured"] + (refit_summary or {}).get("training_seconds_measured", 0)
            ),
        },
    )


def export_vit5(
    ctx: Ctx, recipe: Any, tok: Any, variant: str, training: Mapping[str, Any], n_train: int
) -> dict[str, Any]:
    from se363_experiment_b.artifacts import artifact_dir, existing_ok, finish_export

    out = artifact_dir(ctx.root, ctx.run.manifest, variant)
    if existing_ok(out, ctx.run.manifest["run_id"], variant):
        return {"dir": str(out), "reused": True}
    out.mkdir(parents=True)
    recipe.model.save_pretrained(str(out / "model"), safe_serialization=True)
    tok.save(str(out / "tokenizer.json"))
    added = sorted(data_mod.read_asset(data_mod.VIT5_TOKENS, ctx.root)["added_characters"])
    return finish_export(
        out,
        ctx.cfg,
        ctx.run.manifest,
        variant,
        training,
        {
            "train_articles": n_train,
            "added_characters": added,
            "vocab_size": tok.get_vocab_size(),
            "added_token_ids": ctx.cfg.get("tokenizer", {}).get("added_token_ids", "new_rows"),
        },
        out / "model/model.safetensors",
    )


def verify_artifacts(ctx: Ctx, exports: Mapping[str, Mapping[str, Any]], dev_articles: int) -> dict[str, Any]:
    """On the instance, before packaging: strict reload, equality with the phase's selected checkpoint and
    (B05) Dev regeneration. A failed verification fails the run (the instance is then kept)."""
    from se363_experiment_b.artifacts import verify

    out = {}
    for variant, exp in exports.items():
        ckpt = ctx.run.dir / "checkpoints" / variant / "best.pt"
        rep = verify(Path(exp["dir"]), ctx.device.type, ctx.run.dir, dev_articles, ckpt if ckpt.exists() else None)
        out[variant] = {"passed": rep["passed"], "report": rep["report_path"]}
    ctx.run.write_json("metrics/artifact_verification.json", out)
    failed = [v for v, r in out.items() if not r["passed"]]
    if failed:
        raise RuntimeError(f"artifact reload verification failed for {failed}: see metrics/artifact_verification.json")
    return out


# ----------------------------------------------------------------------------------------- B06 Qwen QLoRA


def run_qwen_sft(ctx: Ctx) -> dict[str, Any]:
    import torch
    from se363_experiment_a import gpu
    from se363_experiment_a.training import seed_everything
    from transformers import AutoTokenizer

    from se363_experiment_b import prompting
    from se363_experiment_b.recipes.qwen_qlora_b import QloraRecipe, add_lora, load_base
    from se363_experiment_b.runner import b0_config, b0_plans
    from se363_experiment_b.sft_data import qwen_examples
    from se363_experiment_b.trainer import BudgetedTrainer, TrainConfig

    device(ctx)
    path = ctx.root / ctx.cfg["model"]["path"]
    tokenizer = AutoTokenizer.from_pretrained(str(path))
    tokenize = lambda t: tokenizer(t, add_special_tokens=False)["input_ids"]  # noqa: E731
    count = lambda t: len(tokenize(t))  # noqa: E731
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    n_ctx = b0_config(ctx.root).runtime.n_ctx
    inner_ids, val_ids, full_ids = ctx.ids("inner_train"), ctx.ids("inner_val"), ctx.ids("train")
    ds = ctx.data.dataset
    plans = b0_plans(ctx.root, [ds.articles[a] for a in sorted(set(full_ids) | set(val_ids) | set(inner_ids))], count)
    ex = {}
    reports = {}
    for name, ids in (("inner_train", inner_ids), ("inner_val", val_ids), ("train", full_ids)):
        ex[name], reports[name] = qwen_examples(ds, ids, plans, system, tokenize, n_ctx)
    ctx.run.write_json("metrics/sft_examples.json", reports)
    tcfg = TrainConfig.from_dict(ctx.cfg["training"])
    m, lora = ctx.cfg["model"], ctx.cfg["lora"]
    guard = guard_for(ctx)
    resume = bool(os.environ.get("SE363_RESUME_RUN_ID"))

    def build(train: list[dict[str, Any]], val: list[dict[str, Any]]) -> Any:
        seed_everything(tcfg.seed)
        if m.get("smoke_overrides"):
            torch.manual_seed(tcfg.seed)
        base = load_base(path, m["quantization"], ctx.device, tcfg.gradient_checkpointing, m.get("smoke_overrides"))
        model = add_lora(base, int(lora["r"]), int(lora["alpha"]), float(lora["dropout"]), tcfg.seed)
        return QloraRecipe(model, train, val, ctx.device, tcfg.batch_size, tokenizer.pad_token_id or 0)

    recipe = build(ex["inner_train"], ex["inner_val"])
    if ctx.device.type == "cuda":
        pre = gpu.memory_probe(recipe.preflight_step(), ctx.device, float(ctx.cfg["hardware"]["gpu_memory_budget_gib"]))
    else:
        pre = {"measured": False, "note": "N/A: CPU smoke run"}
    pre["longest_sequence_tokens"] = reports["train"]["sequence_tokens"]["max"]
    ctx.run.write_json("metrics/gpu_preflight.json", pre)
    inner = BudgetedTrainer(recipe, tcfg, ctx.run, ctx.device, guard, "inner").fit(resume)
    ctx.run.write_json("metrics/training_summary_inner.json", inner)
    adapters = {"inner": export_adapter(ctx, recipe, "inner", inner, len(inner_ids))}
    refit = refit_plan(ctx, guard, inner, len(ex["inner_train"]), len(ex["train"]))
    ctx.run.write_json("metrics/refit_decision.json", refit)
    refit_summary = None
    if refit["refit"]:
        release_gpu(ctx, recipe)
        recipe = build(ex["train"], [])
        refit_summary = BudgetedTrainer(
            recipe, tcfg, ctx.run, ctx.device, guard, "refit", "refit", epochs=refit["epochs"]
        ).fit(resume)
        ctx.run.write_json("metrics/training_summary_refit.json", refit_summary)
        if refit_summary["completed"]:
            adapters["refit"] = export_adapter(ctx, recipe, "refit", refit_summary, len(full_ids))
    release = release_gpu(ctx, recipe)
    del recipe
    gen = {"inner": generate_qwen(ctx, adapters["inner"], ["inner_val", "dev"])}
    if "refit" in adapters:
        gen["refit"] = generate_qwen(ctx, adapters["refit"], ["dev"])
    verification = verify_artifacts(ctx, adapters, 0)
    inner_val_preds = read_jsonl(ctx.run.dir / "predictions/inner_inner_val_predictions.jsonl")
    inner_val_metrics = evaluate_split(ctx, "inner_val", inner_val_preds, tag="diagnostic_")
    pair = pair_record(ctx, refit, refit_summary)
    ctx.run.write_json("metrics/sft_pair_status.json", pair)
    return finish(
        ctx,
        {
            "training_inner": inner,
            "refit": refit,
            "training_refit": refit_summary,
            "adapters": {k: v["dir"] for k, v in adapters.items()},
            "generation": gen,
            "artifact_verification": verification,
            "gpu_release": release,
            "pair_status": pair,
            "inner_val_diagnostic_metrics": inner_val_metrics,
            "budget_guard": guard.log,
            "training_cost_usd": gpu_cost(
                ctx, inner["training_seconds_measured"] + (refit_summary or {}).get("training_seconds_measured", 0)
            ),
        },
    )


def export_adapter(ctx: Ctx, recipe: Any, variant: str, training: Mapping[str, Any], n_train: int) -> dict[str, Any]:
    from se363_experiment_b.artifacts import artifact_dir, copy_base_files, existing_ok, finish_export
    from se363_experiment_b.recipes.qwen_qlora_b import save_adapter

    out = artifact_dir(ctx.root, ctx.run.manifest, variant)
    if existing_ok(out, ctx.run.manifest["run_id"], variant):
        return {"dir": str(out), "reused": True}
    out.mkdir(parents=True)
    files = save_adapter(recipe.model, recipe.checkpoint_state(), out / "adapter")
    base_files = copy_base_files(ctx.root / ctx.cfg["model"]["path"], out / "base")
    return finish_export(
        out,
        ctx.cfg,
        ctx.run.manifest,
        variant,
        training,
        {
            "train_articles": n_train,
            "lora": ctx.cfg["lora"],
            "adapter_files": files,
            "base_files_copied": base_files,
            "base_weights": "not copied: pinned revision",
        },
        out / "adapter/adapter_model.safetensors",
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


RESULT_MARK = "SE363_RESULT "


def generate_qwen(ctx: Ctx, adapter: Mapping[str, Any], splits: Sequence[str]) -> dict[str, Any]:
    """B06 generation, identical to B01 (B0 prompt, B0 chunks, B01 decoding) plus the adapter. On the GPU it
    runs in the vLLM environment (separate process); in the CPU smoke profile with the scripted backend."""
    variant = Path(adapter["dir"]).name.split("__")[-1]
    args = [
        "--run-dir",
        str(ctx.run.dir),
        "--adapter",
        str(Path(adapter["dir"]) / "adapter"),
        "--variant",
        variant,
        "--splits",
        ",".join(splits),
        "--profile",
        ctx.profile,
    ]
    if ctx.cfg.get("inference", {}).get("backend") == "scripted":
        return generate_qwen_main(args)
    python = os.environ.get("SE363_VLLM_PYTHON", str(ctx.root / "experiments/experiment_b/.venv-vllm/bin/python"))
    proc = subprocess.run(
        [python, "-m", "se363_experiment_b.pipeline", *args], capture_output=True, text=True, check=False
    )
    ctx.run.path(f"logs/vllm_generation_{variant}.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"vLLM generation failed (exit {proc.returncode}); see logs/vllm_generation_{variant}.log")
    # vLLM logs to stdout too (also after the result, at shutdown): parse the marked result line
    lines = [x for x in proc.stdout.splitlines() if x.startswith(RESULT_MARK)]
    if not lines:
        raise RuntimeError(f"vLLM generation printed no result line; see logs/vllm_generation_{variant}.log")
    return json.loads(lines[-1][len(RESULT_MARK) :])


def generate_qwen_main(argv: Sequence[str]) -> dict[str, Any]:
    import argparse

    from se363_experiment_b.runner import MethodInputs, b0_plans, derived_config, run_method

    ap = argparse.ArgumentParser()
    for a in ("--run-dir", "--adapter", "--variant", "--splits", "--profile"):
        ap.add_argument(a, required=True)
    args = ap.parse_args(list(argv))
    root = repo_root()
    run_dir = Path(args.run_dir)
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    data = data_mod.load(cfg.get("data", {}).get("source", "auto"), root)
    overrides = dict(cfg.get("baseline_overrides", {}))
    overrides["runtime"] = {**overrides.get("runtime", {}), "seed": int(cfg["inference"]["seed"])}
    config = derived_config(root, run_dir / "inputs", overrides, f"B06-{run_dir.name}")
    from se363_nlp_core.io import sha256_file

    from se363_experiment_b import prompting

    if cfg.get("inference", {}).get("backend") == "scripted":
        from se363_experiment_b.backends import ScriptedBackend

        backend: Any = ScriptedBackend(qwen_counter(root, cfg), config.runtime.n_ctx)
    else:
        from se363_experiment_b.backends import BVllmBackend

        backend = BVllmBackend(config, lora_dir=Path(args.adapter))
    adapter_sha = {p.name: sha256_file(p) for p in sorted(Path(args.adapter).iterdir()) if p.is_file()}
    inputs = MethodInputs("sft", prompting.B01_PROMPT.read_text(encoding="utf-8"))
    out: dict[str, Any] = {"variant": args.variant, "splits": {}}
    limits = cfg.get("data", {})
    for split in args.splits.split(","):
        ids = data.ids(split)
        if limits.get("limit_eval") is not None:
            ids = ids[: int(limits["limit_eval"])]
        articles = [data.dataset.articles[a] for a in ids]
        plans = b0_plans(root, articles, backend.count_tokens)
        res = run_method(
            backend,
            config,
            inputs,
            articles,
            plans,
            run_dir / f"predictions/{args.variant}_{split}_raw_outputs.jsonl",
            run_dir.name,
            extra_fingerprint={"adapter_sha256": adapter_sha},
            log=lambda m: print(m, file=sys.stderr),
        )
        with (run_dir / f"predictions/{args.variant}_{split}_predictions.jsonl").open("w", encoding="utf-8") as h:
            for p in res["predictions"]:
                h.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")
        out["splits"][split] = {"articles": len(ids), "timing": res["timing"]}
    print(RESULT_MARK + json.dumps(out), flush=True)
    return out


# ----------------------------------------------------------------------------------------- entry


def run(experiment_id: str, profile: str) -> dict[str, Any]:
    ctx = start(experiment_id, profile)
    kind = ctx.cfg["method"]["kind"]
    try:
        if kind == "posthoc_b06":
            from se363_experiment_b import posthoc

            return posthoc.run(ctx)
        if kind in ("bx01_verify", "bx02_type_qlora"):
            from se363_experiment_b import extension_run

            return (extension_run.run_bx01 if kind == "bx01_verify" else extension_run.run_bx02)(ctx)
        fn = {"prompting": run_prompting, "sft_vit5": run_vit5, "sft_qwen": run_qwen_sft}[kind]
        return fn(ctx)
    except BaseException as exc:
        fail(ctx, exc)
        raise


if __name__ == "__main__":
    generate_qwen_main(sys.argv[1:])
