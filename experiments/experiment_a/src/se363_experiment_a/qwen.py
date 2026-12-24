"""Qwen3-4B generative NER beyond the zero-shot baseline (A07 few-shot, A08 QLoRA), built on the Initial
Baseline pipeline without modifying it: the same prompt renderer, chunk planner, vLLM backend, checkpointed
``run_task``, ``postprocess_a0`` alignment and eval-v3 evaluator.

A run writes its own baseline-format TOML (``inputs/baseline_config.toml``) derived from
``configs/baseline_v1_vllm.toml`` with only the documented overrides, so the inference fingerprint records
every difference from A00."""

from __future__ import annotations

import copy
import json
import tomllib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.config import BaselineConfig, load_config
from se363_baseline.prompting import render, user_message
from se363_baseline.runner import CheckpointStore, build_predictions, plan_article, run_task
from se363_nlp_core.chunking import TextChunk

from se363_experiment_a.adapters.qwen_json import target_json
from se363_experiment_a.data import Dataset, RepoPaths
from se363_experiment_a.runs import Run

FEWSHOT_HEADER = """

# Worked examples (Train split, gold annotations rendered in the output format above)

Each example shows the user message exactly as you will receive it, then the expected JSON. The examples
illustrate the format and the guideline; they are not part of the article you must annotate.
"""


def fewshot_prompt(base_prompt: str, dataset: Dataset, example_ids: Sequence[str]) -> str:
    """The A0 system prompt followed by complete Train articles and their gold targets."""
    parts = [base_prompt.rstrip(), FEWSHOT_HEADER]
    for k, aid in enumerate(example_ids, start=1):
        art, ref = dataset.articles[aid], dataset.references[aid]
        chunk = TextChunk(0, 0, len(art.clean_content))
        parts.append(
            f"## Example {k}\n\nUser message:\n{user_message(art, chunk, 1)}\n\nExpected output:\n"
            f"{target_json(art, ref)}\n"
        )
    return "\n".join(parts).rstrip() + "\n"


# --------------------------------------------------------------------------- baseline-format config


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    raise TypeError(f"cannot write {type(v).__name__} to TOML")


def dump_toml(data: Mapping[str, Any]) -> str:
    """Minimal TOML writer for the baseline config shape (scalars, lists, nested tables)."""
    lines: list[str] = []

    def table(prefix: str, d: Mapping[str, Any]) -> None:
        scalars = {k: v for k, v in d.items() if not isinstance(v, Mapping)}
        subs = {k: v for k, v in d.items() if isinstance(v, Mapping)}
        if prefix:
            lines.append(f"\n[{prefix}]")
        for k, v in scalars.items():
            key = k if k.replace("_", "").replace("-", "").isalnum() else json.dumps(k)
            lines.append(f"{key} = {_toml_value(v)}")
        for k, v in subs.items():
            key = k if k.replace("_", "").replace("-", "").isalnum() else json.dumps(k)
            table(f"{prefix}.{key}" if prefix else key, v)

    table("", data)
    text = "\n".join(lines).lstrip() + "\n"
    tomllib.loads(text)
    return text


def baseline_config_for_run(
    root: Path,
    run: Run,
    prompt_text: str,
    overrides: Mapping[str, Mapping[str, Any]],
    articles_path: Path,
    annotations_path: Path,
) -> BaselineConfig:
    """Write ``inputs/prompt_a0.md`` and ``inputs/baseline_config.toml`` into the run and load them with the
    baseline's own validating loader. ``overrides`` replaces keys table by table; everything else is A00's."""
    paths = RepoPaths(root)
    raw = tomllib.loads(paths.baseline_config.read_text(encoding="utf-8"))
    cfg = copy.deepcopy(raw)
    prompt_path = run.path("inputs/prompt_a0.md")
    prompt_path.write_text(prompt_text, encoding="utf-8")
    cfg["run_name"] = f"{run.manifest['experiment_id']}-{run.manifest['run_id']}"
    cfg["data"].update(
        articles=str(articles_path),
        source_articles=str(articles_path),
        annotations=str(annotations_path),
        output_dir=str(run.dir / "predictions"),
        smoke_output_dir=str(run.dir / "predictions/smoke"),
    )
    baseline_dir = paths.baseline_config.parent.parent  # prompts in the baseline config are relative to it
    for task in ("a0", "b0"):
        cfg["prompts"][task] = str((baseline_dir / cfg["prompts"][task]).resolve())
    cfg["prompts"]["a0"] = str(prompt_path)
    for table, values in overrides.items():
        target = cfg
        for part in table.split("."):
            target = target.setdefault(part, {})
        target.update(copy.deepcopy(dict(values)))
    toml_path = run.path("inputs/baseline_config.toml")
    toml_path.write_text(dump_toml(cfg), encoding="utf-8")
    return load_config(toml_path, root)


def chunk_plans(config: BaselineConfig, count: Callable[[str], int], articles: Sequence[Any]) -> list[dict[str, Any]]:
    """The A0 chunk plan of every article under ``config`` (prompt, context window and output budget)."""
    system = config.prompt_text("a0")
    out = []
    for art in articles:
        plan = plan_article(art, count, system, config, "a0")
        out.append(
            {
                "article_id": art.article_id,
                "chunks": [[c.start, c.end] for c in plan.chunks],
                "text_budget": plan.text_budget,
                "scaffold_tokens": plan.scaffold_tokens,
                "content_tokens": plan.content_tokens,
            }
        )
    return out


def run_generation(
    config: BaselineConfig, backend: Any, run: Run, articles: Sequence[Any]
) -> tuple[list[dict], list[dict]]:
    """A0-task generation with the baseline's checkpointed runner (resumable), then its post-processing."""
    store = CheckpointStore(run.dir / "predictions/a0_raw_outputs.jsonl", config.inference_fingerprint())
    rows = run_task(config, backend, articles, "a0", store, run.manifest["run_id"], run.manifest["run_id"])
    return rows, build_predictions(articles, rows, "a0")


# --------------------------------------------------------------------------- A08: supervised fine-tuning


def sft_examples(
    config: BaselineConfig, tokenizer: Any, dataset: Dataset, ids: Sequence[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One example per A0 chunk: the rendered A0 prompt (system + user) and the gold JSON of that chunk.
    Loss is on the assistant answer only (prompt tokens are labelled -100). An example longer than the
    context window is an error, not truncated."""
    system = config.prompt_text("a0")

    def count(text: str) -> int:
        return len(tokenizer(text, add_special_tokens=False)["input_ids"])

    out = []
    lengths = []
    for aid in ids:
        art, ref = dataset.articles[aid], dataset.references[aid]
        plan = plan_article(art, count, system, config, "a0")
        for chunk in plan.chunks:
            prompt = render(system, user_message(art, chunk, len(plan.chunks)))
            answer = target_json(art, ref, (chunk.start, chunk.end)) + "<|im_end|>"
            p_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
            a_ids = tokenizer(answer, add_special_tokens=False)["input_ids"]
            n = len(p_ids) + len(a_ids)
            if n > config.runtime.n_ctx:
                raise ValueError(f"{aid} chunk {chunk.index}: {n} tokens > n_ctx {config.runtime.n_ctx}")
            out.append(
                {
                    "article_id": aid,
                    "chunk_index": chunk.index,
                    "input_ids": p_ids + a_ids,
                    "labels": [-100] * len(p_ids) + a_ids,
                }
            )
            lengths.append(n)
    lengths.sort()
    report = {
        "examples": len(out),
        "articles": len(ids),
        "tokens_total": sum(lengths),
        "tokens_max": lengths[-1] if lengths else 0,
        "tokens_median": lengths[len(lengths) // 2] if lengths else 0,
        "answer_tokens_total": sum(sum(1 for x in e["labels"] if x != -100) for e in out),
    }
    return out, report
