"""Resumable generation for the Qwen methods (B01-B04, B06, B07) with the Initial Baseline's checkpoint store
and post-processing.

* Chunk plan: always the B0 plan (``plan_article`` with the B0 system prompt and the unchanged
  ``baseline_v1_vllm.toml``), whatever the method's own context window, so every Qwen method sees exactly
  the chunks B00 saw.
* Raw responses: one checkpoint row per (task, article, chunk), the same row format as
  :func:`se363_baseline.runner.run_task`, keyed by the run's fingerprint (baseline inference fingerprint +
  method inputs: prompt files, demos, candidates, adapter digest). A resumed run reuses matching rows.
* Predictions: :func:`se363_baseline.runner.build_predictions` (``postprocess_b0``: parsing, dedup,
  cross-chunk merge, grounding), unchanged."""

from __future__ import annotations

import copy
import hashlib
import json
import time
import tomllib
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from se363_baseline.config import BaselineConfig, load_config
from se363_baseline.prompting import render, user_message
from se363_baseline.runner import CheckpointStore, ChunkPlan, build_predictions, chunk_key, is_oom, plan_article
from se363_experiment_a.qwen import dump_toml
from se363_nlp_core.contracts import Article
from se363_nlp_core.evidence import ground_excerpt
from se363_nlp_core.parsing import ParseError, extract_json_object

from se363_experiment_b import prompting
from se363_experiment_b.ner_candidates import chunk_names

BASELINE_CONFIG = "experiments/initial_baseline/configs/baseline_v1_vllm.toml"


def b0_config(root: Path) -> BaselineConfig:
    return load_config(root / BASELINE_CONFIG, root)


def derived_config(
    root: Path, out_dir: Path, overrides: Mapping[str, Mapping[str, Any]], run_name: str
) -> BaselineConfig:
    """``baseline_v1_vllm.toml`` with only ``overrides`` replaced (table by table), written to
    ``out_dir/baseline_config.toml`` and loaded with the baseline's validating loader."""
    src = root / BASELINE_CONFIG
    raw = tomllib.loads(src.read_text(encoding="utf-8"))
    cfg = copy.deepcopy(raw)
    cfg["run_name"] = run_name
    for task in ("a0", "b0"):
        cfg["prompts"][task] = str((src.parent.parent / cfg["prompts"][task]).resolve())
    for table, values in overrides.items():
        target = cfg
        for part in table.split("."):
            target = target.setdefault(part, {})
        target.update(copy.deepcopy(dict(values)))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "baseline_config.toml"
    path.write_text(dump_toml(cfg), encoding="utf-8")
    return load_config(path, root)


def b0_plans(root: Path, articles: Sequence[Article], count: Callable[[str], int]) -> dict[str, ChunkPlan]:
    cfg = b0_config(root)
    system = cfg.prompt_text("b0")
    return {a.article_id: plan_article(a, count, system, cfg, "b0") for a in articles}


@dataclass(frozen=True)
class Request:
    base: dict[str, Any]
    prompt: str
    schema_task: str  # schema used for constrained decoding


def _base(fingerprint: str, task: str, article: Article, plan: ChunkPlan, k: int, prompt: str) -> dict[str, Any]:
    chunk = plan.chunks[k]
    return {
        "key": chunk_key(fingerprint, task, article.article_id, chunk),
        "inference_fingerprint": fingerprint,
        "task": task,
        "article_id": article.article_id,
        "chunk_index": chunk.index,
        "chunk_start": chunk.start,
        "chunk_end": chunk.end,
        "n_chunks": len(plan.chunks),
        "content_chars": len(article.clean_content),
        "content_tokens": plan.content_tokens,
        "text_budget_tokens": plan.text_budget,
        "rendered_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }


@dataclass
class MethodInputs:
    """Everything besides the article that enters a prompt."""

    variant: str
    system: str
    demos: Mapping[str, Sequence[tuple[str, str]]] | None = None  # article_id -> demo turns (B02/B03)
    candidates: Mapping[str, Sequence[Mapping[str, Any]]] | None = None  # article_id -> A06 COMPANY mentions
    hint: str = ""
    pass2_system: str = ""
    pass2_template: str = ""

    def fingerprint_payload(self) -> dict[str, Any]:
        def sha(x: Any) -> str:
            return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

        return {
            "variant": self.variant,
            "system_sha256": hashlib.sha256(self.system.encode()).hexdigest(),
            "demos_sha256": sha({k: list(map(list, v)) for k, v in (self.demos or {}).items()}),
            "candidates_sha256": sha(self.candidates or {}),
            "hint_sha256": hashlib.sha256(self.hint.encode()).hexdigest(),
            "pass2_system_sha256": hashlib.sha256(self.pass2_system.encode()).hexdigest(),
            "pass2_template_sha256": hashlib.sha256(self.pass2_template.encode()).hexdigest(),
        }


def fingerprint(config: BaselineConfig, inputs: MethodInputs, extra: Mapping[str, Any] | None = None) -> str:
    payload = {"baseline": config.inference_fingerprint(), "method": inputs.fingerprint_payload(), **(extra or {})}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def first_pass_requests(
    inputs: MethodInputs, articles: Sequence[Article], plans: Mapping[str, ChunkPlan], fp: str
) -> list[Request]:
    out = []
    for a in articles:
        plan = plans[a.article_id]
        n = len(plan.chunks)
        for k, chunk in enumerate(plan.chunks):
            if inputs.variant in ("zero_shot", "sft"):
                prompt, task, schema = render(inputs.system, user_message(a, chunk, n)), "b0", "b0"
            elif inputs.variant in ("fewshot_fixed", "fewshot_retrieval"):
                demos = (inputs.demos or {})[a.article_id]
                prompt = prompting.render_with_demos(inputs.system, demos, user_message(a, chunk, n))
                task, schema = "b0", "b0"
            elif inputs.variant == "ner_assisted":
                names = chunk_names((inputs.candidates or {})[a.article_id], chunk)
                prompt = render(inputs.system, prompting.b04_user(a, chunk, n, names, inputs.hint))
                task, schema = "b0", "b0"
            elif inputs.variant == "evidence_first":
                prompt, task, schema = render(inputs.system, user_message(a, chunk, n)), "b07p1", "b07p1"
            else:
                raise ValueError(inputs.variant)
            out.append(Request(_base(fp, task, a, plan, k, prompt), prompt, schema))
    return out


def parse_candidates(row: Mapping[str, Any], article: Article) -> tuple[list[list[str]] | None, dict[str, int]]:
    """Pass-1 candidates of one chunk (None when the response failed) and grounding diagnostics."""
    stats = {"candidates": 0, "excerpts": 0, "ungrounded_excerpts": 0}
    if row.get("error") or row.get("finish_reason") == "length":
        return None, stats
    try:
        payload = extract_json_object(str(row["raw_text"]))
    except ParseError:
        return None, stats
    items = payload.get("candidates")
    if not isinstance(items, list):
        return None, stats
    out = []
    for item in items:
        ev = item.get("evidence") if isinstance(item, Mapping) else None
        if isinstance(ev, list):
            ev = [x for x in ev if isinstance(x, str) and x.strip()]
            if ev:
                out.append(ev)
                stats["candidates"] += 1
                stats["excerpts"] += len(ev)
                stats["ungrounded_excerpts"] += sum(ground_excerpt(article, x) is None for x in ev)
    return out, stats


def second_pass_requests(
    inputs: MethodInputs,
    articles: Sequence[Article],
    plans: Mapping[str, ChunkPlan],
    fp: str,
    pass1: Mapping[str, Mapping[str, Any]],
) -> tuple[list[Request], list[dict[str, Any]], list[dict[str, Any]]]:
    """Pass-2 requests; chunks whose pass 1 failed get an error row, chunks without candidates an empty
    result (no request). Returns (requests, synthetic rows, per-chunk pass-1 diagnostics)."""
    reqs, synthetic, diag = [], [], []
    for a in articles:
        plan = plans[a.article_id]
        n = len(plan.chunks)
        for k, chunk in enumerate(plan.chunks):
            key1 = chunk_key(fp, "b07p1", a.article_id, chunk)
            cands, stats = parse_candidates(pass1[key1], a)
            prompt = render(
                inputs.pass2_system, prompting.b07_pass2_user(a, chunk, n, cands or [], inputs.pass2_template)
            )
            base = _base(fp, "b0", a, plan, k, prompt)
            diag.append({"article_id": a.article_id, "chunk_index": k, "pass1_ok": cands is not None, **stats})
            if cands is None:
                synthetic.append(
                    {
                        **base,
                        "raw_text": "",
                        "finish_reason": "error",
                        "error": "pass 1 failed",
                        "prompt_tokens": None,
                        "completion_tokens": 0,
                        "latency_s": None,
                        "timing": None,
                        "oom": False,
                        "synthetic": True,
                    }
                )
            elif not cands:
                synthetic.append(
                    {
                        **base,
                        "raw_text": '{"events": []}',
                        "finish_reason": "skipped_no_candidates",
                        "error": None,
                        "prompt_tokens": None,
                        "completion_tokens": 0,
                        "latency_s": None,
                        "timing": None,
                        "oom": False,
                        "synthetic": True,
                    }
                )
            else:
                reqs.append(Request(base, prompt, "b07p2"))
    return reqs, synthetic, diag


def generate(
    backend: Any,
    store: CheckpointStore,
    requests: Sequence[Request],
    max_tokens: int,
    run_id: str,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Generate every request missing from the checkpoint, batch by batch; failures are recorded as rows."""
    pending = [r for r in requests if store.get(r.base["key"]) is None]
    size = max(1, backend.batch_size)
    started = time.perf_counter()
    for b, offset in enumerate(range(0, len(pending), size)):
        batch = pending[offset : offset + size]
        t0 = time.perf_counter()
        groups: dict[str, list[int]] = {}
        for i, r in enumerate(batch):
            groups.setdefault(r.schema_task, []).append(i)
        results: list[Any] = [None] * len(batch)
        failure = None
        try:
            for schema, idx in groups.items():
                gens = backend.generate_batch([batch[i].prompt for i in idx], schema, max_tokens)
                for i, g in zip(idx, gens, strict=True):
                    results[i] = g
        except Exception as exc:  # recorded; the articles stay in the denominator
            failure = (f"{type(exc).__name__}: {exc}", traceback.format_exc(limit=3))
        wall = round(time.perf_counter() - t0, 3)
        for r, g in zip(batch, results, strict=True):
            row = dict(r.base, run_id=run_id, batch_index=b, batch_requests=len(batch), batch_wall_s=wall)
            if g is None:
                err = failure[0] if failure else "no generation returned"
                row.update(
                    raw_text="",
                    prompt_tokens=None,
                    completion_tokens=0,
                    finish_reason="error",
                    latency_s=None,
                    timing=None,
                    error=err,
                    oom=is_oom(err),
                )
            else:
                row.update(
                    raw_text=g.text,
                    prompt_tokens=g.prompt_tokens,
                    completion_tokens=g.completion_tokens,
                    finish_reason=g.finish_reason,
                    latency_s=g.latency_s,
                    timing=g.timing,
                    error=g.error,
                    oom=bool(g.error) and is_oom(g.error),
                )
            store.append(row)
        log(f"batch {b}: {len(batch)} requests in {wall:.1f}s ({offset + len(batch)}/{len(pending)})")
    return {
        "requested": len(requests),
        "generated": len(pending),
        "reused": len(requests) - len(pending),
        "seconds": round(time.perf_counter() - started, 3),
    }


def run_method(
    backend: Any,
    config: BaselineConfig,
    inputs: MethodInputs,
    articles: Sequence[Article],
    plans: Mapping[str, ChunkPlan],
    store_path: Path,
    run_id: str,
    extra_fingerprint: Mapping[str, Any] | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """All passes of one method on ``articles``; returns predictions (B0 format), raw rows and diagnostics."""
    fp = fingerprint(config, inputs, extra_fingerprint)
    store = CheckpointStore(store_path, fp)
    max_tokens = config.generation.max_tokens["b0"]
    first = first_pass_requests(inputs, articles, plans, fp)
    timing = {"pass1": generate(backend, store, first, max_tokens, run_id, log)}
    diag: list[dict[str, Any]] = []
    if inputs.variant == "evidence_first":
        pass1 = {r.base["key"]: store.get(r.base["key"]) for r in first}
        second, synthetic, diag = second_pass_requests(inputs, articles, plans, fp, pass1)
        for row in synthetic:
            if store.get(row["key"]) is None:
                store.append(dict(row, run_id=run_id))
        timing["pass2"] = generate(backend, store, second, max_tokens, run_id, log)
        timing["pass2"]["synthetic_rows"] = len(synthetic)
    rows = [dict(r) for r in store.records.values()]
    predictions = build_predictions(articles, rows, "b0")
    return {"fingerprint": fp, "predictions": predictions, "rows": rows, "timing": timing, "pass1_diagnostics": diag}
