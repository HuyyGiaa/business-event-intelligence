"""Runs of the Experiment B Extension (BX01, BX02) and their CPU preflight. See :mod:`extension` and :mod:`bx02`
for the methods. Dev labels are read only by :func:`se363_experiment_b.pipeline.evaluate_split` after the
predictions are written (and by the separate diagnostic audit)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.prompting import render
from se363_baseline.runner import CheckpointStore, build_predictions
from se363_nlp_core.io import sha256_file

from se363_experiment_b import bx02 as bx02_mod
from se363_experiment_b import extension as ext
from se363_experiment_b import prompting

EXP = "experiments/experiment_b"
RESULT_MARK = "SE363_RESULT "


def _sha(x: Any) -> str:
    raw = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def guideline_text() -> str:
    """The frozen guideline part of the B0/B01 system prompt (from its guideline heading to the end), verbatim."""
    text = prompting.B01_PROMPT.read_text(encoding="utf-8")
    i = text.index("# Frozen guideline excerpts")
    return text[i:]


def verifier_system(root: Path, cfg: Mapping[str, Any]) -> str:
    tmpl = (root / EXP / cfg["method"]["verifier_system"]).read_text(encoding="utf-8")
    return tmpl.format(guideline=guideline_text())


def _pinned(root: Path, m: Mapping[str, Any], key: str) -> dict[str, dict[str, Any]]:
    path = root / m[key]
    got = sha256_file(path)
    if got != m[f"{key}_sha256"]:
        raise RuntimeError(f"{key}: digest {got} differs from the pinned {m[f'{key}_sha256']}")
    return {p["article_id"]: p for p in ext.read_jsonl(path)}


def _config(ctx: Any) -> Any:
    from se363_experiment_b.runner import derived_config

    overrides = dict(ctx.cfg.get("baseline_overrides", {}))
    overrides["runtime"] = {**overrides.get("runtime", {}), "seed": int(ctx.cfg["inference"]["seed"])}
    return derived_config(ctx.root, ctx.run.dir / "inputs", overrides, f"{ctx.eid}-{ctx.run.manifest['run_id']}")


# ----------------------------------------------------------------------------------------- BX01


def bx01_requests(
    root: Path, cfg: Mapping[str, Any], dataset: Any, ids: Sequence[str], b06: Mapping, b03: Mapping, fp: str
) -> tuple[list[dict[str, Any]], list[tuple[dict[str, Any], str]], str]:
    """Filter records of every candidate and (base row, rendered prompt) for those sent to the verifier."""
    m = cfg["method"]
    system = verifier_system(root, cfg)
    user_tmpl = (root / EXP / m["verifier_user"]).read_text(encoding="utf-8")
    cands, pairs = [], []
    for aid in ids:
        art = dataset.articles[aid]
        recs = ext.bx01_candidates(art, b06[aid], b03[aid], float(m["duplicate_evidence_overlap"]))
        for c in recs:
            if c["decision"] != "to_verifier":
                continue
            cand = b03[aid]["events"][c["candidate_index"]]
            prompt = render(system, ext.verifier_user(art, b06[aid].get("events") or [], cand, user_tmpl))
            key = _sha(f"{fp}|bx01v|{aid}|{c['candidate_index']}")
            base = {
                "key": key,
                "inference_fingerprint": fp,
                "task": "bx01v",
                "article_id": aid,
                "candidate_index": c["candidate_index"],
                "rendered_prompt_sha256": _sha(prompt),
            }
            pairs.append((base, prompt))
        cands.extend(recs)
    return cands, pairs, system


def run_bx01(ctx: Any) -> dict[str, Any]:
    from se363_experiment_b.pipeline import evaluate_split, finish, gpu_cost, write_predictions
    from se363_experiment_b.posthoc import _skip_row
    from se363_experiment_b.runner import Request, generate

    m = ctx.cfg["method"]
    b06 = _pinned(ctx.root, m, "b06_predictions")
    b03 = _pinned(ctx.root, m, "b03_predictions")
    config = _config(ctx)
    t0 = time.perf_counter()
    if ctx.cfg.get("inference", {}).get("backend") == "scripted":
        from se363_experiment_b.backends import ScriptedBackend
        from se363_experiment_b.pipeline import qwen_counter

        backend: Any = ScriptedBackend(qwen_counter(ctx.root, ctx.cfg), config.runtime.n_ctx)
    else:
        from se363_experiment_b.backends import BVllmBackend

        backend = BVllmBackend(config)
        backend._schemas["bx01v"] = json.loads(json.dumps(ext.VERIFY_SCHEMA))
    load_s = round(time.perf_counter() - t0, 3)
    ids = ctx.ids("dev")
    ds = ctx.data.dataset
    fp = _sha(
        {
            "baseline": config.inference_fingerprint(),
            "system": _sha(verifier_system(ctx.root, ctx.cfg)),
            "user": _sha((ctx.root / EXP / m["verifier_user"]).read_text(encoding="utf-8")),
            "b06": m["b06_predictions_sha256"],
            "b03": m["b03_predictions_sha256"],
            "schema": ext.VERIFY_SCHEMA,
            "max_tokens": int(m["verifier_max_tokens"]),
        }
    )
    cands, pairs, system = bx01_requests(ctx.root, ctx.cfg, ds, ids, b06, b03, fp)
    max_out = int(m["verifier_max_tokens"])
    limit = config.runtime.n_ctx - max_out - 16
    store = CheckpointStore(ctx.run.path("predictions/dev_verifier_raw_outputs.jsonl"), fp)
    requests, budget = [], []
    for base, prompt in pairs:
        n = backend.count_tokens(prompt)
        budget.append(
            {
                "article_id": base["article_id"],
                "candidate_index": base["candidate_index"],
                "prompt_tokens": n,
                "fits": n <= limit,
            }
        )
        if n <= limit:
            requests.append(Request(base, prompt, "bx01v"))
        elif store.get(base["key"]) is None:
            store.append(_skip_row(base, ctx.run.manifest["run_id"], n, limit))
    ctx.run.write_jsonl("metrics/context_budget.jsonl", budget)
    timing = generate(backend, store, requests, max_out, ctx.run.manifest["run_id"], ctx.log)
    verdicts = {}
    for base, _ in pairs:
        row = store.get(base["key"])
        decision, reason = (None, "") if row is None or row.get("error") else ext.parse_verdict(row.get("raw_text", ""))
        if row is not None and row.get("finish_reason") == "length":
            decision = None
        verdicts[(base["article_id"], base["candidate_index"])] = (decision, reason, row)
    for c in cands:
        v = verdicts.get((c["article_id"], c["candidate_index"]))
        if v is None:
            continue
        decision, reason, row = v
        c.update(
            stage="verifier",
            verdict=decision or "INVALID",
            verifier_reason=reason,
            decision="added" if decision == "ACCEPT" else "rejected",
            reason="verifier_accept"
            if decision == "ACCEPT"
            else ("verifier_reject" if decision else "verifier_invalid"),
            verifier_finish_reason=(row or {}).get("finish_reason"),
            verifier_prompt_tokens=(row or {}).get("prompt_tokens"),
        )
    final = ext.union_predictions({a: b06[a] for a in ids}, b03, cands, lambda c: c.get("decision") == "added", "bx01")
    ctx.run.write_jsonl("predictions/dev_candidate_log.jsonl", cands)
    write_predictions(ctx, "dev", final)
    reasons: dict[str, int] = {}
    for c in cands:
        reasons[c["reason"]] = reasons.get(c["reason"], 0) + 1
    verdict_counts: dict[str, int] = {}
    for c in cands:
        if "verdict" in c:
            verdict_counts[c["verdict"]] = verdict_counts.get(c["verdict"], 0) + 1
    rows = list(store.records.values())
    out = {
        "method": m,
        "post_hoc": True,
        "extension": True,
        "engine_load_seconds": load_s,
        "engine": backend.metadata() if hasattr(backend, "metadata") else None,
        "articles": len(ids),
        "candidates": {
            "b03_events": len(cands),
            "decisions": reasons,
            "to_verifier": len(pairs),
            "verdicts": verdict_counts,
            "added": reasons.get("verifier_accept", 0),
            "articles_with_added_events": sum(p["bx01"]["added"] > 0 for p in final),
        },
        "requests": {
            "sent": len(requests),
            "skipped_context_budget": sum(not b["fits"] for b in budget),
            "max_prompt_tokens": max((b["prompt_tokens"] for b in budget), default=0),
            "limit_prompt_tokens": limit,
            "finish_reasons": {k: sum(r.get("finish_reason") == k for r in rows) for k in ("stop", "length", "error")},
            "tokens": {
                "prompt": sum(r.get("prompt_tokens") or 0 for r in rows),
                "completion": sum(r.get("completion_tokens") or 0 for r in rows),
            },
        },
        "timing": timing,
        "generation_cost_usd": gpu_cost(ctx, timing["seconds"]),
        "prompt_sha256": {
            "system": _sha(system),
            "user": _sha((ctx.root / EXP / m["verifier_user"]).read_text(encoding="utf-8")),
        },
        "baseline_fingerprint": config.inference_fingerprint(),
    }
    out["metrics"] = evaluate_split(ctx, "dev", final)
    ctx.log(f"dev: {len(ids)} articles, {len(pairs)} verifier requests, {timing['seconds']:.0f}s")
    return finish(ctx, out)


# ----------------------------------------------------------------------------------------- BX02


def _init_adapter(ctx: Any, recipe: Any) -> dict[str, Any]:
    """Load the B06 inner adapter into the fresh LoRA model (digest-checked) and check the load is exact."""
    import torch
    from safetensors.torch import load_file

    m = ctx.cfg["method"]
    path = ctx.root / m["init_adapter"]
    got = {
        "model": sha256_file(path / "adapter_model.safetensors"),
        "config": sha256_file(path / "adapter_config.json"),
    }
    want = {"model": m["init_adapter_model_sha256"], "config": m["init_adapter_config_sha256"]}
    if got != want:
        raise RuntimeError(f"init adapter digests differ: {got} != {want}")
    state = load_file(str(path / "adapter_model.safetensors"))
    recipe.load_checkpoint_state(state)
    now = recipe.checkpoint_state()
    norm = lambda k: k.replace(".default", "")  # noqa: E731
    now_n = {norm(k): v for k, v in now.items()}
    missing = [k for k in state if k not in now_n]
    diff = max(
        (float((now_n[k].float() - v.float().cpu()).abs().max()) for k, v in state.items() if k in now_n), default=0.0
    )
    cfg_saved = json.loads((path / "adapter_config.json").read_text(encoding="utf-8"))
    lora = ctx.cfg["lora"]
    same_cfg = (
        int(cfg_saved["r"]) == int(lora["r"])
        and int(cfg_saved["lora_alpha"]) == int(lora["alpha"])
        and abs(float(cfg_saved["lora_dropout"]) - float(lora["dropout"])) < 1e-9
        and sorted(cfg_saved["target_modules"]) == sorted(lora["target_modules"])
    )
    rep = {
        "path": m["init_adapter"],
        "sha256": got,
        "tensors": len(state),
        "missing_after_load": missing,
        "max_abs_difference_after_load": diff,
        "lora_config_matches": same_cfg,
        "torch": torch.__version__,
    }
    if missing or diff > 0 or not same_cfg:
        raise RuntimeError(f"B06 inner adapter did not load exactly: {rep}")
    return rep


def run_bx02(ctx: Any) -> dict[str, Any]:
    import torch
    from se363_experiment_a import gpu
    from se363_experiment_a.training import seed_everything
    from transformers import AutoTokenizer

    from se363_experiment_b.pipeline import (
        device,
        evaluate_split,
        export_adapter,
        finish,
        gpu_cost,
        guard_for,
        release_gpu,
        verify_artifacts,
    )
    from se363_experiment_b.recipes.qwen_qlora_b import QloraRecipe, add_lora, load_base
    from se363_experiment_b.runner import b0_config, b0_plans
    from se363_experiment_b.trainer import BudgetedTrainer, TrainConfig

    device(ctx)
    m = ctx.cfg["method"]
    path = ctx.root / ctx.cfg["model"]["path"]
    tokenizer = AutoTokenizer.from_pretrained(str(path))
    tokenize = lambda t: tokenizer(t, add_special_tokens=False)["input_ids"]  # noqa: E731
    count = lambda t: len(tokenize(t))  # noqa: E731
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    template = (ctx.root / EXP / m["instruction"]).read_text(encoding="utf-8")
    n_ctx = b0_config(ctx.root).runtime.n_ctx
    tr_ids, val_ids = ctx.ids("inner_train"), ctx.ids("inner_val")
    ds = ctx.data.dataset
    plans = b0_plans(ctx.root, [ds.articles[a] for a in tr_ids + val_ids], count)
    rate, nseed = float(m["negative_rate"]), int(m["negative_seed"])
    ex_tr, rep_tr = bx02_mod.type_examples(ds, tr_ids, plans, system, tokenize, n_ctx, rate, nseed, template)
    ex_val, rep_val = bx02_mod.type_examples(ds, val_ids, plans, system, tokenize, n_ctx, rate, nseed, template)
    ctx.run.write_json("metrics/sft_examples.json", {"inner_train": rep_tr, "inner_val": rep_val})
    ctx.run.write_jsonl(
        "metrics/training_pairs.jsonl",
        [
            {k: e[k] for k in ("article_id", "chunk_index", "event_type", "positive")}
            | {"split": s, "tokens": len(e["input_ids"])}
            for s, exs in (("inner_train", ex_tr), ("inner_val", ex_val))
            for e in exs
        ],
    )
    tcfg = TrainConfig.from_dict(ctx.cfg["training"])
    mm, lora = ctx.cfg["model"], ctx.cfg["lora"]
    seed_everything(tcfg.seed)
    if mm.get("smoke_overrides"):
        torch.manual_seed(tcfg.seed)
    base = load_base(path, mm["quantization"], ctx.device, tcfg.gradient_checkpointing, mm.get("smoke_overrides"))
    model = add_lora(base, int(lora["r"]), int(lora["alpha"]), float(lora["dropout"]), tcfg.seed)
    recipe = QloraRecipe(model, ex_tr, ex_val, ctx.device, tcfg.batch_size, tokenizer.pad_token_id or 0)
    init = _init_adapter(ctx, recipe) if m.get("init_adapter") else {"note": "smoke: fresh LoRA on a tiny random model"}
    ctx.run.write_json("metrics/init_adapter.json", init)
    if ctx.device.type == "cuda":
        pre = gpu.memory_probe(recipe.preflight_step(), ctx.device, float(ctx.cfg["hardware"]["gpu_memory_budget_gib"]))
        # the probe's backward pass leaves no update (zero_grad, no optimizer step): the init weights are unchanged
    else:
        pre = {"measured": False, "note": "N/A: CPU smoke run"}
    pre["longest_sequence_tokens"] = rep_tr["sequence_tokens"]["max"]
    ctx.run.write_json("metrics/gpu_preflight.json", pre)
    guard = guard_for(ctx)
    trainer = BudgetedTrainer(recipe, tcfg, ctx.run, ctx.device, guard, "inner")
    v0 = time.perf_counter()
    val0 = trainer.validation_loss()
    epoch0 = {
        "phase": "inner",
        "epoch": 0,
        "val_loss": round(val0, 6),
        "val_seconds": round(time.perf_counter() - v0, 3),
        "note": "initial adapter (B06 inner, or the fresh smoke LoRA) before any BX02 step; not selectable",
    }
    ctx.run.write_json("metrics/initial_val_loss.json", epoch0)
    ctx.log(f"epoch 0 inner-val loss {val0:.4f}")
    resume = bool(os.environ.get("SE363_RESUME_RUN_ID"))
    inner = trainer.fit(resume)
    inner["initial_val_loss"] = epoch0
    ctx.run.write_json("metrics/training_summary_inner.json", inner)
    adapters = {"inner": export_adapter(ctx, recipe, "inner", inner, len(tr_ids))}
    del model, base  # the recipe holds the only remaining reference; release_gpu drops it
    release = release_gpu(ctx, recipe, trainer)
    del recipe, trainer
    gen = bx02_generate(ctx, adapters["inner"])
    verification = verify_artifacts(ctx, adapters, 0)
    final = ext.read_jsonl(ctx.run.dir / "predictions/dev_predictions.jsonl")
    metrics = evaluate_split(ctx, "dev", final)
    return finish(
        ctx,
        {
            "method": m,
            "post_hoc": True,
            "extension": True,
            "init_adapter": init,
            "training_inner": inner,
            "adapters": {k: v["dir"] for k, v in adapters.items()},
            "generation": gen,
            "artifact_verification": verification,
            "gpu_release": release,
            "budget_guard": guard.log,
            "training_cost_usd": gpu_cost(ctx, inner["training_seconds_measured"] + epoch0["val_seconds"]),
            "metrics": metrics,
        },
    )


def bx02_generate(ctx: Any, adapter: Mapping[str, Any]) -> dict[str, Any]:
    args = ["--run-dir", str(ctx.run.dir), "--adapter", str(Path(adapter["dir"]) / "adapter")]
    if ctx.cfg.get("inference", {}).get("backend") == "scripted":
        return bx02_generate_main(args)
    python = os.environ.get("SE363_VLLM_PYTHON", str(ctx.root / EXP / ".venv-vllm/bin/python"))
    proc = subprocess.run(
        [python, "-m", "se363_experiment_b.extension_run", *args], capture_output=True, text=True, check=False
    )
    ctx.run.path("logs/vllm_generation_bx02.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"vLLM generation failed (exit {proc.returncode}); see logs/vllm_generation_bx02.log")
    lines = [x for x in proc.stdout.splitlines() if x.startswith(RESULT_MARK)]
    if not lines:
        raise RuntimeError("vLLM generation printed no result line; see logs/vllm_generation_bx02.log")
    return json.loads(lines[-1][len(RESULT_MARK) :])


def bx02_requests(
    articles: Sequence[Any], plans: Mapping[str, Any], system: str, template: str, fp: str
) -> list[tuple[dict[str, Any], str]]:
    """Article-major order (the six type requests of a chunk are adjacent: shared prefix in one batch)."""
    from se363_baseline.runner import chunk_key

    from se363_experiment_b.runner import _base

    defs = bx02_mod.type_definitions(system)
    pairs = []
    for a in articles:
        plan = plans[a.article_id]
        n = len(plan.chunks)
        for k, chunk in enumerate(plan.chunks):
            for t in ext.TYPES:
                prompt = render(system, bx02_mod.type_user(a, chunk, n, t, defs, template))
                base = _base(fp, "b0", a, plan, k, prompt)
                base["key"] = chunk_key(fp, f"bx02:{t}", a.article_id, chunk)
                base["bx02_type"] = t
                pairs.append((base, prompt))
    return pairs


def bx02_generate_main(argv: Sequence[str]) -> dict[str, Any]:
    import argparse

    from se363_experiment_a.data import repo_root

    from se363_experiment_b import data as data_mod
    from se363_experiment_b.pipeline import qwen_counter
    from se363_experiment_b.posthoc import _skip_row, context_budget
    from se363_experiment_b.runner import Request, b0_plans, derived_config, generate

    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--adapter", required=True)
    args = ap.parse_args(list(argv))
    root = repo_root()
    run_dir = Path(args.run_dir)
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    m = cfg["method"]
    data = data_mod.load(cfg.get("data", {}).get("source", "auto"), root)
    overrides = dict(cfg.get("baseline_overrides", {}))
    overrides["runtime"] = {**overrides.get("runtime", {}), "seed": int(cfg["inference"]["seed"])}
    config = derived_config(root, run_dir / "inputs", overrides, f"BX02-{run_dir.name}")
    if cfg.get("inference", {}).get("backend") == "scripted":
        from se363_experiment_b.backends import ScriptedBackend

        backend: Any = ScriptedBackend(qwen_counter(root, cfg), config.runtime.n_ctx)
    else:
        from se363_experiment_b.backends import BVllmBackend

        backend = BVllmBackend(config, lora_dir=Path(args.adapter))
    adapter_sha = {p.name: sha256_file(p) for p in sorted(Path(args.adapter).iterdir()) if p.is_file()}
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    template = (root / EXP / m["instruction"]).read_text(encoding="utf-8")
    ids = data.ids("dev")
    if cfg.get("data", {}).get("limit_eval") is not None:
        ids = ids[: int(cfg["data"]["limit_eval"])]
    articles = [data.dataset.articles[a] for a in ids]
    plans = b0_plans(root, articles, backend.count_tokens)
    fp = _sha(
        {
            "baseline": config.inference_fingerprint(),
            "system": _sha(system),
            "instruction": _sha(template),
            "adapter_sha256": adapter_sha,
            "types": list(ext.TYPES),
        }
    )
    pairs = bx02_requests(articles, plans, system, template, fp)
    budget = context_budget(config, backend.count_tokens, pairs)
    for b, (base, _) in zip(budget, pairs, strict=True):
        b["bx02_type"] = base["bx02_type"]
    with (run_dir / "metrics/context_budget.jsonl").open("w", encoding="utf-8") as h:
        for b in budget:
            h.write(json.dumps(b) + "\n")
    store = CheckpointStore(run_dir / "predictions/dev_raw_outputs.jsonl", fp)
    requests = []
    for (base, prompt), b in zip(pairs, budget, strict=True):
        if b["fits"]:
            requests.append(Request(base, prompt, "b0"))
        elif store.get(base["key"]) is None:
            store.append(_skip_row(base, run_dir.name, b["prompt_tokens"], b["limit_prompt_tokens"]))
    t0 = time.perf_counter()
    timing = generate(
        backend, store, requests, config.generation.max_tokens["b0"], run_dir.name, lambda s: print(s, file=sys.stderr)
    )
    rows = [dict(r) for r in store.records.values()]
    per_type_preds = {}
    for t in ext.TYPES:
        per_type_preds[t] = build_predictions(articles, [r for r in rows if r.get("bx02_type") == t], "b0")
    final, merge_log = [], []
    for i, a in enumerate(articles):
        per_type = {t: per_type_preds[t][i]["events"] for t in ext.TYPES}
        events, log = ext.merge_typed(a, per_type, float(m["duplicate_evidence_overlap"]))
        statuses = {t: per_type_preds[t][i]["status"] for t in ext.TYPES}
        failures = {t: per_type_preds[t][i].get("chunk_failures") for t in ext.TYPES}
        n_failed = sum(s == "failed" for s in statuses.values())
        status = (
            "failed"
            if n_failed == len(ext.TYPES)
            else ("partial" if n_failed or any(s != "ok" for s in statuses.values()) else "ok")
        )
        final.append(
            {
                "article_id": a.article_id,
                "status": status,
                "events": events,
                "n_chunks": len(plans[a.article_id].chunks),
                "bx02": {
                    "per_type_status": statuses,
                    "per_type_chunk_failures": failures,
                    "per_type_events": {t: len(per_type[t]) for t in ext.TYPES},
                    "merged_events": len(events),
                },
            }
        )
        merge_log.extend(log)

    def dump(name: str, items: Sequence[Mapping[str, Any]]) -> None:
        with (run_dir / name).open("w", encoding="utf-8") as h:
            for x in items:
                h.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n")

    for t in ext.TYPES:
        dump(f"predictions/dev_type_{t}_predictions.jsonl", per_type_preds[t])
    dump("predictions/dev_merge_log.jsonl", merge_log)
    dump("predictions/dev_predictions.jsonl", final)
    fates: dict[str, int] = {}
    for r in merge_log:
        fates[r["fate"]] = fates.get(r["fate"], 0) + 1
    out = {
        "articles": len(ids),
        "requests": len(pairs),
        "requests_per_type": len(pairs) // len(ext.TYPES),
        "skipped_context_budget": sum(not b["fits"] for b in budget),
        "max_prompt_tokens": max(b["prompt_tokens"] for b in budget),
        "limit_prompt_tokens": budget[0]["limit_prompt_tokens"],
        "finish_reasons": {k: sum(r.get("finish_reason") == k for r in rows) for k in ("stop", "length", "error")},
        "tokens": {
            "prompt": sum(r.get("prompt_tokens") or 0 for r in rows),
            "completion": sum(r.get("completion_tokens") or 0 for r in rows),
        },
        "timing": timing,
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "merge": {
            **fates,
            "type_mismatch": sum(r["type_mismatch"] for r in merge_log),
            "cross_type_near_duplicates_kept": sum("cross_type_near_duplicate_of" in r for r in merge_log),
        },
        "engine": backend.metadata() if hasattr(backend, "metadata") else None,
        "adapter_sha256": adapter_sha,
    }
    print(RESULT_MARK + json.dumps(out), flush=True)
    return out


# ----------------------------------------------------------------------------------------- preflight


def preflight(root: Path, dataset: Any, ev: Any, data: Any) -> dict[str, Any]:
    """CPU preflight of both extension experiments (real Qwen3 tokenizer, no model): BX01 candidate audit and
    verifier context budget; BX02 pair counts, tokens, optimizer steps, Dev request plan and context budget."""
    import tempfile

    from transformers import AutoTokenizer

    from se363_experiment_b import config as config_mod
    from se363_experiment_b.pipeline import qwen_counter
    from se363_experiment_b.posthoc import context_budget
    from se363_experiment_b.runner import b0_config, b0_plans, derived_config

    out: dict[str, Any] = {}
    # BX01
    cfg1 = config_mod.load("BX01", "full")
    audit = ext.bx01_audit(root, dataset, ev)
    b06 = _pinned(root, cfg1["method"], "b06_predictions")
    b03 = _pinned(root, cfg1["method"], "b03_predictions")
    count = qwen_counter(root, cfg1)
    _, pairs, _ = bx01_requests(root, cfg1, dataset, dataset.ids("dev"), b06, b03, "preflight")
    toks = sorted(count(p) for _, p in pairs)
    with tempfile.TemporaryDirectory() as tmp:
        ov = dict(cfg1["baseline_overrides"])
        c1 = derived_config(root, Path(tmp), ov, "BX01-preflight")
    limit = c1.runtime.n_ctx - int(cfg1["method"]["verifier_max_tokens"]) - 16
    out["BX01"] = {
        **{k: v for k, v in audit.items() if not k.startswith("_")},
        "verifier_requests": len(pairs),
        "verifier_prompt_tokens": {"max": toks[-1], "median": toks[len(toks) // 2], "total": sum(toks)} if toks else {},
        "limit_prompt_tokens": limit,
        "requests_over_budget": sum(t > limit for t in toks),
        "temperature": c1.generation.temperature,
    }
    # BX02
    cfg2 = config_mod.load("BX02", "full")
    m = cfg2["method"]
    tok = AutoTokenizer.from_pretrained(str(root / cfg2["model"]["path"]))
    tz = lambda t: tok(t, add_special_tokens=False)["input_ids"]  # noqa: E731
    cnt = lambda t: len(tz(t))  # noqa: E731
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    template = (root / EXP / m["instruction"]).read_text(encoding="utf-8")
    tr_ids, val_ids, dev_ids = data.ids("inner_train"), data.ids("inner_val"), dataset.ids("dev")
    plans = b0_plans(root, [dataset.articles[a] for a in tr_ids + val_ids + dev_ids], cnt)
    n_ctx = b0_config(root).runtime.n_ctx
    ex_tr, rep_tr = bx02_mod.type_examples(
        dataset, tr_ids, plans, system, tz, n_ctx, float(m["negative_rate"]), int(m["negative_seed"]), template
    )
    ex_val, rep_val = bx02_mod.type_examples(
        dataset, val_ids, plans, system, tz, n_ctx, float(m["negative_rate"]), int(m["negative_seed"]), template
    )
    tr = cfg2["training"]
    steps = -(-len(ex_tr) // (int(tr["batch_size"]) * int(tr["grad_accum"])))
    with tempfile.TemporaryDirectory() as tmp:
        c2 = derived_config(root, Path(tmp), dict(cfg2["baseline_overrides"]), "BX02-preflight")
    dev_pairs = bx02_requests([dataset.articles[a] for a in dev_ids], plans, system, template, "preflight")
    budget = context_budget(c2, cnt, dev_pairs)
    dt = sorted(b["prompt_tokens"] for b in budget)
    # B06 measured: inner epoch 1,223 s for 740 train + 186 val examples (2.475 M + 0.628 M tokens)
    ms_train, ms_val = 0.456e-3, 0.152e-3
    tr_tok, val_tok = rep_tr["sequence_tokens"]["total"], rep_val["sequence_tokens"]["total"]
    epoch_s = tr_tok * ms_train + val_tok * ms_val
    out["BX02"] = {
        "inner_train": rep_tr,
        "inner_val": rep_val,
        "optimizer_steps_per_epoch": steps,
        "max_epochs": int(tr["epochs"]),
        "estimate": {
            "basis": "B06 inner run on an RTX 4090: 0.456 ms per training token, about 0.152 ms per validation token",
            "epoch_seconds": round(epoch_s),
            "initial_val_seconds": round(val_tok * ms_val),
            "training_seconds_worst_case": round(int(tr["epochs"]) * epoch_s + val_tok * ms_val),
            "all_negatives_epoch_seconds_reference": None,
        },
        "dev_requests": len(dev_pairs),
        "dev_requests_per_type": len(dev_pairs) // len(ext.TYPES),
        "dev_prompt_tokens": {"max": dt[-1], "median": dt[len(dt) // 2], "total": sum(dt)},
        "limit_prompt_tokens": budget[0]["limit_prompt_tokens"],
        "requests_over_budget": sum(not b["fits"] for b in budget),
        "vram_reference": (
            "B06 inner: peak 15.8 GiB allocated / 19.4 GiB reserved at 5,520-token sequences "
            "(same model, LoRA, batch 1)"
        ),
    }
    return out


if __name__ == "__main__":
    bx02_generate_main(sys.argv[1:])
