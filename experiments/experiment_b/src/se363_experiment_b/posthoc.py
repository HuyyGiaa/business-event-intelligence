"""Post-hoc exploratory experiments B08 and B09 on top of the official B06 refit adapter (owner 2026-12-28).

Both were proposed after the Experiment B Dev results and the Advanced Error Analysis; each runs one
configuration, they are independent of each other, and neither changes the evaluator.

* **B08** (``variant = "chunked"``): B06 generation with the repository's chunk planner
  (:func:`se363_baseline.runner.plan_article`) at 1,024 text tokens per chunk and 200 overlap instead of 3,000/200.
  Chunk outputs go through the unchanged B0 post-processing (``build_predictions``: parse, exact dedup within
  a chunk, cross-chunk merge, grounding). :func:`chunk_merge_log` records, for every chunk event, whether it is
  kept, folded into an event of another chunk, or kept beside a near-duplicate; nothing is dropped silently.
* **B09** (``variant = "recovery"``): pass 1 = the official B06 refit Dev predictions (read, digest-checked,
  never regenerated); pass 2 = the same adapter, B0 prompt, B0 chunk plan and decoding, with the pass-1 events
  listed after the article (``prompts/b09_missing_events_v1.md``). :func:`recovery_merge` keeps every pass-1
  event and adds a pass-2 event only if all its evidence is verbatim in the article and it does not duplicate a
  kept event. No reference annotation is read before scoring. Every request is checked against the context
  window before generation; a request that does not fit is not truncated: it is skipped and logged.

Runs in the vLLM environment on the GPU (``BVllmBackend`` with the LoRA adapter), or with the scripted backend
in the CPU smoke profile."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.evaluation import event_item, evidence_score, normalize_name
from se363_baseline.prompting import render, user_message
from se363_baseline.runner import (
    CheckpointStore,
    ChunkPlan,
    _decode,
    build_predictions,
    plan_article,
)
from se363_nlp_core.contracts import Article
from se363_nlp_core.evidence import dedupe_events, ground_excerpt
from se363_nlp_core.io import sha256_file
from se363_nlp_core.parsing import ParseError, parse_events

from se363_experiment_b import prompting


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def check_adapter(root: Path, cfg: Mapping[str, Any]) -> dict[str, Any]:
    """The adapter is used in place (no copy); its two weight/config files must match the pinned digests."""
    a = cfg["adapter"]
    path = root / a["path"]
    got = {
        "adapter_model.safetensors": sha256_file(path / "adapter_model.safetensors"),
        "adapter_config.json": sha256_file(path / "adapter_config.json"),
    }
    want = {"adapter_model.safetensors": a["adapter_model_sha256"], "adapter_config.json": a["adapter_config_sha256"]}
    if got != want:
        raise RuntimeError(f"B06 refit adapter digests differ: {got} != {want}")
    return {"path": str(a["path"]), "source_run": a["source_run"], "variant": a["variant"], "sha256": got}


# ----------------------------------------------------------------------------------------- B08


def chunk_plans(articles: Sequence[Article], count: Any, config: Any, system: str) -> dict[str, ChunkPlan]:
    """The repository planner with the derived config (its [chunking] carries B08's size and overlap)."""
    return {a.article_id: plan_article(a, count, system, config, "b0") for a in articles}


def _chunk_events(row: Mapping[str, Any]) -> tuple[list[Any], str | None]:
    payload, failure = _decode(row)
    if failure is not None:
        return [], failure
    try:
        parsed = parse_events(payload or {})
    except ParseError:
        return [], "schema_mismatch"
    kept, _ = dedupe_events(parsed.events)
    return kept, None


def chunk_merge_log(article: Article, rows: Sequence[Mapping[str, Any]], prediction: Mapping[str, Any]) -> list[dict]:
    """One record per event of every chunk: where it ended up in the merged prediction.

    ``kept``: it is a merged event as returned (first occurrence); ``folded``: its evidence was unioned into an
    event of another chunk (same type, same participants, overlapping evidence: the B0 merge rule);
    ``kept_near_duplicate``: kept, while an event of another chunk has the same type and overlapping evidence
    but different participants (not merged by the B0 rule; both stay in the prediction). Flags: evidence that
    is not grounded (e.g. cut at a chunk edge) and evidence inside a chunk-overlap region."""
    rows = sorted(rows, key=lambda r: r["chunk_index"])
    finals = prediction["events"]
    final_keys = [
        (e["event_type"], frozenset(normalize_name(p) for p in e["participants"]), tuple(e["evidence"])) for e in finals
    ]
    overlaps = [
        (rows[i]["chunk_start"], rows[i - 1]["chunk_end"]) for i in range(1, len(rows))
    ]  # character ranges seen by two chunks
    all_chunk_events = []
    out = []
    for row in rows:
        events, failure = _chunk_events(row)
        if failure:
            out.append({"article_id": article.article_id, "chunk_index": row["chunk_index"], "chunk_failure": failure})
        for k, ev in enumerate(events):
            all_chunk_events.append((row["chunk_index"], k, ev))
    seen_final: set[int] = set()
    for ci, k, ev in all_chunk_events:
        parts = frozenset(normalize_name(p) for p in ev.participants)
        spans = [ground_excerpt(article, x) for x in ev.evidence]
        same = [i for i, (t, p, _) in enumerate(final_keys) if t == ev.event_type and p == parts]
        exact = [i for i in same if final_keys[i][2] == tuple(ev.evidence) and i not in seen_final]
        cover = [i for i in same if set(ev.evidence) <= set(final_keys[i][2])]
        target = exact[0] if exact else (cover[0] if cover else None)
        if target is None:
            fate = "missing_from_merge"  # must not happen; recorded so a test can assert it never does
        elif target in seen_final:
            fate = "folded"
        else:
            fate = "kept"
            seen_final.add(target)
        near = [
            (cj, kj)
            for cj, kj, other in all_chunk_events
            if cj != ci
            and other.event_type == ev.event_type
            and frozenset(normalize_name(p) for p in other.participants) != parts
            and evidence_score(
                event_item(article, other.event_type, other.participants, other.evidence).spans,
                event_item(article, ev.event_type, ev.participants, ev.evidence).spans,
            )
            > 0
        ]
        if fate == "kept" and near:
            fate = "kept_near_duplicate"
        in_overlap = any(
            s is not None and s.field == "clean_content" and s.start < hi and s.end > lo
            for s in spans
            for lo, hi in overlaps
        )
        out.append(
            {
                "article_id": article.article_id,
                "chunk_index": ci,
                "event_index_in_chunk": k,
                "event_type": ev.event_type,
                "participants": list(ev.participants),
                "evidence": list(ev.evidence),
                "fate": fate,
                "merged_event_index": target,
                "near_duplicates_other_chunks": near,
                "ungrounded_excerpts": sum(s is None for s in spans),
                "evidence_in_chunk_overlap": in_overlap,
            }
        )
    return out


# ----------------------------------------------------------------------------------------- B09


def event_listing(events: Sequence[Mapping[str, Any]]) -> str:
    lines = []
    for k, e in enumerate(events, start=1):
        parts = ", ".join(e.get("participants") or []) or "(none)"
        quoted = " | ".join(f'"{x}"' for x in e.get("evidence") or [])
        lines.append(f"[{k}] event_type: {e['event_type']}; participants: {parts}; evidence: {quoted}")
    return "\n".join(lines) if lines else "(none)"


def recovery_user(article: Article, chunk: Any, n_chunks: int, pass1_events: Sequence[Mapping], hint: str) -> str:
    return user_message(article, chunk, n_chunks) + "\n\n" + hint.format(events=event_listing(pass1_events))


def recovery_merge(
    article: Article,
    pass1: Mapping[str, Any],
    pass2: Mapping[str, Any],
    accept: Sequence[str],
    threshold: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pass-1 events unchanged + accepted pass-2 events; one log record per pass-2 candidate."""
    p1 = list(pass1["events"])
    kept = [event_item(article, e["event_type"], e["participants"], e["evidence"]) for e in p1]
    events = list(p1)
    log = []
    for j, e in enumerate(pass2["events"]):
        methods = [g["method"] if g else None for g in e.get("evidence_grounding") or []]
        rec: dict[str, Any] = {
            "article_id": article.article_id,
            "candidate_index": j,
            "event_type": e["event_type"],
            "participants": list(e["participants"]),
            "evidence": list(e["evidence"]),
            "grounding_methods": methods,
        }
        if not e["evidence"]:
            rec.update(decision="rejected", reason="no_evidence")
        elif any(m not in accept for m in methods):
            rec.update(decision="rejected", reason="evidence_not_verbatim")
        else:
            item = event_item(article, e["event_type"], e["participants"], e["evidence"])
            scores = [evidence_score(item.spans, k.spans) for k in kept]
            best = max(range(len(scores)), key=scores.__getitem__) if scores else None
            if best is not None and scores[best] >= threshold:
                reason = "duplicate_of_pass1" if best < len(p1) else "duplicate_of_added"
                rec.update(
                    decision="rejected",
                    reason=reason,
                    duplicate_of=best,
                    duplicate_type_differs=kept[best].event_type != e["event_type"],
                    evidence_overlap=round(scores[best], 4),
                )
            else:
                rec.update(
                    decision="added",
                    reason="new_grounded_event",
                    max_overlap_with_kept=(round(scores[best], 4) if best is not None else 0.0),
                )
                events.append(e)
                kept.append(item)
        log.append(rec)
    merged = dict(pass1)
    merged["events"] = events
    merged["b09"] = {
        "pass1_events": len(p1),
        "pass2_candidates": len(pass2["events"]),
        "added": sum(r["decision"] == "added" for r in log),
        "pass2_status": pass2["status"],
        "pass2_chunk_failures": pass2["chunk_failures"],
    }
    return merged, log


# ----------------------------------------------------------------------------------------- run


def _config(ctx: Any) -> Any:
    from se363_experiment_b.runner import derived_config

    overrides = dict(ctx.cfg.get("baseline_overrides", {}))
    overrides["runtime"] = {**overrides.get("runtime", {}), "seed": int(ctx.cfg["inference"]["seed"])}
    if ctx.cfg["method"]["variant"] == "chunked":
        overrides["chunking"] = dict(ctx.cfg["method"]["chunking"])
    return derived_config(ctx.root, ctx.run.dir / "inputs", overrides, f"{ctx.eid}-{ctx.run.manifest['run_id']}")


def _backend(ctx: Any, config: Any) -> Any:
    from se363_experiment_b.pipeline import qwen_counter

    if ctx.cfg.get("inference", {}).get("backend") == "scripted":
        from se363_experiment_b.backends import ScriptedBackend

        return ScriptedBackend(qwen_counter(ctx.root, ctx.cfg), config.runtime.n_ctx)
    from se363_experiment_b.backends import BVllmBackend

    return BVllmBackend(config, lora_dir=ctx.root / ctx.cfg["adapter"]["path"])


def _skip_row(base: Mapping[str, Any], run_id: str, tokens: int, limit: int) -> dict[str, Any]:
    return {
        **base,
        "run_id": run_id,
        "raw_text": "",
        "finish_reason": "error",
        "error": f"skipped: prompt {tokens} + output budget exceeds the context window ({limit}); not truncated",
        "prompt_tokens": tokens,
        "completion_tokens": 0,
        "latency_s": None,
        "timing": None,
        "oom": False,
        "synthetic": True,
    }


def context_budget(config: Any, count: Any, prompts: Sequence[tuple[Mapping[str, Any], str]]) -> list[dict]:
    """Prompt tokens + output budget + safety margin vs the context window, per request."""
    limit = config.runtime.n_ctx - config.generation.max_tokens["b0"] - config.chunking.safety_margin_tokens
    return [
        {
            "article_id": base["article_id"],
            "chunk_index": base["chunk_index"],
            "n_chunks": base["n_chunks"],
            "prompt_tokens": (n := count(prompt)),
            "limit_prompt_tokens": limit,
            "fits": n <= limit,
        }
        for base, prompt in prompts
    ]


def run(ctx: Any) -> dict[str, Any]:
    from se363_experiment_b.pipeline import evaluate_split, finish, gpu_cost, write_predictions
    from se363_experiment_b.runner import MethodInputs, Request, _base, b0_plans, fingerprint, generate

    m = ctx.cfg["method"]
    variant = m["variant"]
    adapter = check_adapter(ctx.root, ctx.cfg)
    config = _config(ctx)
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    if system != config.prompt_text("b0"):
        raise RuntimeError("B01/B06 system prompt differs from the B0 prompt")
    t0 = time.perf_counter()
    backend = _backend(ctx, config)
    load_s = round(time.perf_counter() - t0, 3)
    count = backend.count_tokens
    run_id = ctx.run.manifest["run_id"]
    split = "dev"
    ids = ctx.ids(split)
    ds = ctx.data.dataset
    articles = [ds.articles[a] for a in ids]
    extra: dict[str, Any] = {"adapter_sha256": adapter["sha256"], "posthoc": ctx.eid}
    out: dict[str, Any] = {"adapter": adapter, "engine_load_seconds": load_s, "split": split, "articles": len(ids)}
    if hasattr(backend, "metadata"):
        out["engine"] = backend.metadata()
    if variant == "chunked":
        plans = chunk_plans(articles, count, config, system)
        inputs = MethodInputs("sft", system)
    else:
        plans = b0_plans(ctx.root, articles, count)
        hint = (ctx.root / "experiments/experiment_b" / m["hint"]).read_text(encoding="utf-8")
        inputs = MethodInputs("b09_recovery", system, hint=hint)
        p1_path = ctx.root / m["pass1_predictions"]
        if sha256_file(p1_path) != m["pass1_predictions_sha256"]:
            raise RuntimeError("pass-1 (B06 refit Dev) predictions differ from the pinned digest")
        pass1 = {p["article_id"]: p for p in read_jsonl(p1_path)}
        extra["pass1_sha256"] = m["pass1_predictions_sha256"]
    fp = fingerprint(config, inputs, extra)
    store = CheckpointStore(ctx.run.path(f"predictions/{split}_raw_outputs.jsonl"), fp)
    pairs = []
    for a in articles:
        plan = plans[a.article_id]
        n = len(plan.chunks)
        for k, chunk in enumerate(plan.chunks):
            if variant == "chunked":
                user = user_message(a, chunk, n)
            else:
                user = recovery_user(a, chunk, n, pass1[a.article_id]["events"], inputs.hint)
            prompt = render(system, user)
            pairs.append((_base(fp, "b0", a, plan, k, prompt), prompt))
    budget = context_budget(config, count, pairs)
    ctx.run.write_jsonl("metrics/context_budget.jsonl", budget)
    requests = []
    for (base, prompt), b in zip(pairs, budget, strict=True):
        if b["fits"]:
            requests.append(Request(base, prompt, "b0"))
        elif store.get(base["key"]) is None:
            store.append(_skip_row(base, run_id, b["prompt_tokens"], b["limit_prompt_tokens"]))
            ctx.log(f"context budget: {base['article_id']} chunk {base['chunk_index']} skipped (not truncated)")
    timing = generate(backend, store, requests, config.generation.max_tokens["b0"], run_id, ctx.log)
    rows = [dict(r) for r in store.records.values()]
    raw_preds = build_predictions(articles, rows, "b0")
    out["chunks"] = {
        "requests": len(pairs),
        "skipped_context_budget": sum(not b["fits"] for b in budget),
        "max_prompt_tokens": max(b["prompt_tokens"] for b in budget),
        "limit_prompt_tokens": budget[0]["limit_prompt_tokens"] if budget else None,
        "chunks_per_article": {
            "mean": round(len(pairs) / max(1, len(articles)), 3),
            "max": max(len(p.chunks) for p in plans.values()),
            "multi_chunk_articles": sum(len(p.chunks) > 1 for p in plans.values()),
        },
    }
    out["finish_reasons"] = {k: sum(r.get("finish_reason") == k for r in rows) for k in ("stop", "length", "error")}
    out["tokens"] = {
        "prompt": sum(r.get("prompt_tokens") or 0 for r in rows),
        "completion": sum(r.get("completion_tokens") or 0 for r in rows),
    }
    out["timing"] = timing
    out["generation_cost_usd"] = gpu_cost(ctx, timing["seconds"])
    if variant == "chunked":
        by_article: dict[str, list] = {}
        for r in rows:
            by_article.setdefault(r["article_id"], []).append(r)
        merge_log = [
            rec
            for a, p in zip(articles, raw_preds, strict=True)
            for rec in chunk_merge_log(a, by_article[a.article_id], p)
        ]
        ctx.run.write_jsonl(f"predictions/{split}_chunk_merge_log.jsonl", merge_log)
        fates = [r.get("fate") for r in merge_log if "fate" in r]
        out["merge"] = {f: fates.count(f) for f in ("kept", "folded", "kept_near_duplicate", "missing_from_merge")}
        out["merge"]["chunk_failures"] = sum("chunk_failure" in r for r in merge_log)
        out["merge"]["evidence_in_chunk_overlap"] = sum(bool(r.get("evidence_in_chunk_overlap")) for r in merge_log)
        out["merge"]["events_with_ungrounded_excerpts"] = sum(bool(r.get("ungrounded_excerpts")) for r in merge_log)
        if out["merge"]["missing_from_merge"]:
            raise RuntimeError("a chunk event is missing from the merged prediction")
        final = raw_preds
    else:
        write_predictions(ctx, f"{split}_pass2", raw_preds)
        final, cand_log = [], []
        for a, p2 in zip(articles, raw_preds, strict=True):
            merged, log = recovery_merge(
                a, pass1[a.article_id], p2, tuple(m["accept_grounding"]), float(m["duplicate_evidence_overlap"])
            )
            final.append(merged)
            cand_log.extend(log)
        ctx.run.write_jsonl(f"predictions/{split}_candidate_log.jsonl", cand_log)
        reasons: dict[str, int] = {}
        for r in cand_log:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        out["recovery"] = {
            "pass1_events": sum(len(pass1[a]["events"]) for a in ids),
            "pass2_candidates": len(cand_log),
            "added": reasons.get("new_grounded_event", 0),
            "decisions": reasons,
            "articles_with_added_events": sum(p["b09"]["added"] > 0 for p in final),
            "pass2_failed_articles": sum(p["b09"]["pass2_status"] != "ok" for p in final),
        }
    write_predictions(ctx, split, final)
    out["metrics"] = evaluate_split(ctx, split, final)
    ctx.log(f"{split}: {len(ids)} articles, {len(pairs)} requests, {timing['seconds']:.0f}s")
    return finish(
        ctx,
        {
            "method": m,
            "post_hoc": True,
            "post_hoc_note": "post-hoc exploratory experiment proposed after the Dev results; one configuration",
            "baseline_fingerprint": config.inference_fingerprint(),
            "prompt_sha256": {"system": _sha(system), **({"hint": _sha(inputs.hint)} if inputs.hint else {})},
            **out,
        },
    )


def preflight(experiment_id: str) -> dict[str, Any]:
    """CPU preflight on all Dev articles (no model): chunk plans and per-request context budget with the real
    Qwen3 tokenizer, request counts for the throughput estimate, and the adapter/pass-1 digests."""
    from se363_experiment_a.data import repo_root

    from se363_experiment_b import config as config_mod
    from se363_experiment_b import data as data_mod
    from se363_experiment_b.pipeline import qwen_counter
    from se363_experiment_b.runner import b0_plans, derived_config

    root = repo_root()
    cfg = config_mod.load(experiment_id, "full")
    m = cfg["method"]
    adapter = check_adapter(root, cfg)
    data = data_mod.load("auto", root)
    ds = data.dataset
    ids = data.ids("dev")
    articles = [ds.articles[a] for a in ids]
    overrides = dict(cfg.get("baseline_overrides", {}))
    overrides["runtime"] = {"seed": int(cfg["inference"]["seed"])}
    if m["variant"] == "chunked":
        overrides["chunking"] = dict(m["chunking"])
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        config = derived_config(root, Path(tmp), overrides, f"{experiment_id}-preflight")
    count = qwen_counter(root, cfg)
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    b0 = b0_plans(root, articles, count)
    if m["variant"] == "chunked":
        plans = chunk_plans(articles, count, config, system)
        pass1 = None
    else:
        plans = b0
        if sha256_file(root / m["pass1_predictions"]) != m["pass1_predictions_sha256"]:
            raise RuntimeError("pass-1 digest differs")
        pass1 = {p["article_id"]: p for p in read_jsonl(root / m["pass1_predictions"])}
        hint = (root / "experiments/experiment_b" / m["hint"]).read_text(encoding="utf-8")
    pairs = []
    for a in articles:
        plan = plans[a.article_id]
        n = len(plan.chunks)
        for k, chunk in enumerate(plan.chunks):
            user = (
                user_message(a, chunk, n)
                if pass1 is None
                else recovery_user(a, chunk, n, pass1[a.article_id]["events"], hint)
            )
            pairs.append(({"article_id": a.article_id, "chunk_index": k, "n_chunks": n}, render(system, user)))
    budget = context_budget(config, count, pairs)
    toks = sorted(b["prompt_tokens"] for b in budget)
    n_chunks = [len(p.chunks) for p in plans.values()]
    report = {
        "experiment_id": experiment_id,
        "split": "dev",
        "articles": len(ids),
        "adapter": adapter,
        "chunking": {
            "max_text_tokens": config.chunking.max_text_tokens,
            "overlap_tokens": config.chunking.overlap_tokens,
        },
        "requests": len(pairs),
        "requests_b06": sum(len(p.chunks) for p in b0.values()),
        "chunks_per_article": {
            "mean": round(sum(n_chunks) / len(n_chunks), 3),
            "max": max(n_chunks),
            "histogram": {str(k): n_chunks.count(k) for k in sorted(set(n_chunks))},
        },
        "prompt_tokens": {"max": toks[-1], "median": toks[len(toks) // 2], "total": sum(toks)},
        "limit_prompt_tokens": budget[0]["limit_prompt_tokens"],
        "n_ctx": config.runtime.n_ctx,
        "max_output_tokens": config.generation.max_tokens["b0"],
        "requests_over_budget": sum(not b["fits"] for b in budget),
        "text_truncated": False,
        "coverage_checked": "plan_article asserts full coverage of clean_content for every article",
    }
    if pass1 is not None:
        report["pass1_events"] = sum(len(p["events"]) for p in pass1.values())
        report["pass1_articles"] = len(pass1)
    return report
