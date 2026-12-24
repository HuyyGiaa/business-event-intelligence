"""Orchestration for the Qwen3 experiments A07 (few-shot) and A08 (QLoRA), on top of :mod:`qwen`.

Environments: generation needs vLLM, whose torch build conflicts with the training stack, so it runs in a
separate uv environment of this project (``UV_PROJECT_ENVIRONMENT=.venv-vllm uv sync --extra vllm``). A07's
notebook runs in that environment; A08 trains in the CUDA environment and calls :func:`main` (``python -m
se363_experiment_a.generative``) in the vLLM environment for its Dev generation."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from se363_baseline.backend import Generation
from se363_baseline.config import load_config
from se363_baseline.prompting import scaffold_tokens
from se363_nlp_core.io import iter_jsonl

from se363_experiment_a.data import RepoPaths

QWEN_DIR = "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"


def qwen_counter(root: Path) -> Any:
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(root / QWEN_DIR)

    def count(text: str) -> int:
        return len(tok(text, add_special_tokens=False)["input_ids"])

    count.tokenizer = tok  # type: ignore[attr-defined]
    return count


def extra_prompt_tokens(count: Any, base_prompt: str, new_prompt: str, articles: Sequence[Any]) -> list[int]:
    """Scaffold tokens added by the new system prompt, per article (must be one constant)."""
    return sorted({scaffold_tokens(count, new_prompt, a) - scaffold_tokens(count, base_prompt, a) for a in articles})


def a00_chunk_plans(root: Path) -> dict[str, list[list[int]]]:
    plans: dict[str, list[tuple[int, int, int]]] = {}
    for r in iter_jsonl(RepoPaths(root).a0_baseline_dir / "a0_raw_outputs.jsonl"):
        plans.setdefault(r["article_id"], []).append((r["chunk_index"], r["chunk_start"], r["chunk_end"]))
    return {a: [[s, e] for _, s, e in sorted(v)] for a, v in plans.items()}


def compare_chunk_plans(plans: Sequence[dict[str, Any]], reference: dict[str, list[list[int]]]) -> dict[str, Any]:
    differ = [p["article_id"] for p in plans if reference.get(p["article_id"]) != p["chunks"]]
    return {
        "articles": len(plans),
        "identical": len(plans) - len(differ),
        "different": differ,
        "chunks": sum(len(p["chunks"]) for p in plans),
    }


class ScriptedBackend:
    """Smoke tests only: no model. Answers every request with an empty entity list (a valid A0 response)
    and counts tokens with the real Qwen3 tokenizer, so prompts, chunking, checkpointing, post-processing and
    evaluation run end to end. Its scores are meaningless by construction."""

    batch_size = 8

    def __init__(self, count: Any) -> None:
        self.count_tokens = count

    def generate_batch(self, prompts: Sequence[str], task: str, max_tokens: int) -> list[Generation]:
        return [Generation('{"entities": []}', self.count_tokens(p), 6, "stop", None) for p in prompts]

    def metadata(self) -> dict[str, str]:
        return {"engine": "scripted smoke backend (no model)"}


def vllm_generate(root: Path, run_dir: Path, article_ids: Sequence[str], data_source: str = "auto") -> dict[str, Any]:
    """Generation for the A0 task with the run's ``inputs/baseline_config.toml`` through the baseline vLLM
    backend. Resumable: finished chunks are reused from ``predictions/a0_raw_outputs.jsonl``."""
    from se363_baseline.backend import create_backend
    from se363_baseline.runner import CheckpointStore, build_predictions, run_task

    from se363_experiment_a.data import load_dataset

    config = load_config(run_dir / "inputs/baseline_config.toml", root)
    dataset = load_dataset(data_source)
    articles = [dataset.articles[a] for a in article_ids]
    backend = create_backend(config)
    store = CheckpointStore(run_dir / "predictions/a0_raw_outputs.jsonl", config.inference_fingerprint())
    run_id = run_dir.name.removeprefix("run_")
    rows = run_task(config, backend, articles, "a0", store, run_id, run_id)
    preds = build_predictions(articles, rows, "a0")
    with (run_dir / "predictions/a0_predictions_generated.jsonl").open("w", encoding="utf-8") as h:
        for p in preds:
            h.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")
    meta = backend.metadata() if hasattr(backend, "metadata") else {}
    return {"chunks": len(rows), "articles": len(preds), "engine": meta}


def call_vllm_env(root: Path, run_dir: Path, article_ids: Sequence[str]) -> dict[str, Any]:
    """Run :func:`vllm_generate` in the separate vLLM environment (``SE363_VLLM_PYTHON`` or .venv-vllm)."""
    python = os.environ.get("SE363_VLLM_PYTHON", str(root / "experiments/experiment_a/.venv-vllm/bin/python"))
    if not Path(python).exists():
        raise FileNotFoundError(f"vLLM environment not found: {python}")
    ids_file = run_dir / "inputs/dev_ids.json"
    ids_file.write_text(json.dumps(list(article_ids)))
    proc = subprocess.run(
        [python, "-m", "se363_experiment_a.generative", "--run-dir", str(run_dir), "--ids", str(ids_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    (run_dir / "logs/vllm_generation.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"vLLM generation failed (exit {proc.returncode}); see logs/vllm_generation.log")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def main(argv: list[str] | None = None) -> int:
    from se363_experiment_a.data import repo_root

    parser = argparse.ArgumentParser(prog="python -m se363_experiment_a.generative")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--ids", required=True, help="JSON list of Dev article ids")
    args = parser.parse_args(argv)
    ids = json.loads(Path(args.ids).read_text())
    result = vllm_generate(repo_root(), Path(args.run_dir), ids)
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
