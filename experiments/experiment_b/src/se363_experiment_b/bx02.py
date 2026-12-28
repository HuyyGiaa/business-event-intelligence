"""BX02 event-type-conditioned QLoRA (Experiment B Extension, exploratory; owner approval 2026-12-28).

Adapted from guideline-based instruction tuning for event extraction (Findings ACL 2025); not a reproduction.

* **Request:** the B06 request (B0 system prompt with the frozen guideline, B0 user message of one B0 chunk)
  followed by ``prompts/bx02_type_instruction_v1.md``: one target event type and its guideline definition
  (the row of table 4.1, verbatim). The instruction comes last, so the six requests of a chunk share the
  system + article prefix (vLLM prefix caching).
* **Target:** the reference events of the chunk (B06's chunk rule, :mod:`targets`) whose type is the prompt's
  type, schema unchanged; ``{"events": []}`` when there is none. Several events of one type stay together.
* **Training pairs** (:func:`type_examples`): every (chunk, type) pair with at least one event, plus negative
  pairs chosen by a deterministic hash of (seed, article, type) at a rate fixed in the config before training
  (:func:`se363_experiment_b.extension.negative_pick`). Inner-val uses the same rule.
* **Initialisation:** the B06 **inner** adapter (trained on inner-train only), so inner-val is still unseen and
  is a valid early-stopping set. The B06 refit adapter has seen inner-val and is not used for training.
* **Inference:** every Dev chunk x all six types (gold types never restrict the requests); per-type
  predictions go through B0 post-processing, then :func:`se363_experiment_b.extension.merge_typed`."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.prompting import render, user_message
from se363_baseline.runner import ChunkPlan
from se363_experiment_a.data import Dataset

from se363_experiment_b.extension import TYPES, negative_pick
from se363_experiment_b.prompting import B01_PROMPT, PROMPTS
from se363_experiment_b.sft_data import QWEN_END, _stats
from se363_experiment_b.targets import ChunkTargetReport, chunk_targets, events_json

TYPE_INSTRUCTION = PROMPTS / "bx02_type_instruction_v1.md"


def type_definitions(guideline: str | None = None) -> dict[str, dict[str, str]]:
    """Rows of guideline table 4.1 (``| type | Include | Distinction |``), verbatim."""
    text = guideline if guideline is not None else B01_PROMPT.read_text(encoding="utf-8")
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\| (\w+) \| (.+?) \| (.+?) \|$", line.strip())
        if m and m.group(1) in TYPES:
            out[m.group(1)] = {"include": m.group(2).strip(), "distinction": m.group(3).strip()}
    if set(out) != set(TYPES):
        raise ValueError(f"guideline table 4.1 rows missing: {sorted(set(TYPES) - set(out))}")
    return out


def type_instruction(event_type: str, defs: Mapping[str, Mapping[str, str]], template: str) -> str:
    d = defs[event_type]
    return template.format(event_type=event_type, include=d["include"], distinction=d["distinction"])


def type_user(article: Any, chunk: Any, n_chunks: int, event_type: str, defs: Mapping, template: str) -> str:
    return user_message(article, chunk, n_chunks) + "\n\n" + type_instruction(event_type, defs, template)


def type_examples(
    dataset: Dataset,
    ids: Sequence[str],
    plans: Mapping[str, ChunkPlan],
    system: str,
    tokenize: Callable[[str], list[int]],
    n_ctx: int,
    negative_rate: float,
    seed: int,
    template: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Positive (chunk, type) pairs + hash-sampled negative pairs; loss on the answer only; no truncation."""
    defs = type_definitions(system)
    out, report = [], ChunkTargetReport()
    lengths, answers = [], []
    counts = {"positive_pairs": 0, "negative_pairs_total": 0, "negative_pairs_kept": 0}
    per_type = {t: {"positive": 0, "negative_kept": 0, "events": 0, "multi_event_pairs": 0} for t in TYPES}
    for aid in ids:
        art, ref = dataset.articles[aid], dataset.references[aid]
        plan = plans[aid]
        targets, rep = chunk_targets(art, ref, plan.chunks)
        report.add(rep)
        for chunk, events in zip(plan.chunks, targets, strict=True):
            for t in TYPES:
                mine = [e for e in events if e.event_type == t]
                if mine:
                    counts["positive_pairs"] += 1
                    per_type[t]["positive"] += 1
                    per_type[t]["events"] += len(mine)
                    per_type[t]["multi_event_pairs"] += len(mine) > 1
                else:
                    counts["negative_pairs_total"] += 1
                    if not negative_pick(f"{aid}#{chunk.index}", t, seed, negative_rate):
                        continue
                    counts["negative_pairs_kept"] += 1
                    per_type[t]["negative_kept"] += 1
                p_ids = tokenize(render(system, type_user(art, chunk, len(plan.chunks), t, defs, template)))
                a_ids = tokenize(events_json(mine) + QWEN_END)
                n = len(p_ids) + len(a_ids)
                if n > n_ctx:
                    raise ValueError(f"{aid} chunk {chunk.index} type {t}: {n} tokens > n_ctx {n_ctx}")
                out.append(
                    {
                        "article_id": aid,
                        "chunk_index": chunk.index,
                        "event_type": t,
                        "positive": bool(mine),
                        "input_ids": p_ids + a_ids,
                        "labels": [-100] * len(p_ids) + a_ids,
                    }
                )
                lengths.append(n)
                answers.append(len(a_ids))
    return out, {
        "examples": len(out),
        "articles": len(ids),
        "negative_rate": negative_rate,
        "negative_seed": seed,
        **counts,
        "per_type": per_type,
        "sequence_tokens": _stats(lengths),
        "answer_tokens": _stats(answers),
        "chunk_targets": report.as_dict(),
    }


def load_template(root: Path | None = None) -> str:
    return TYPE_INSTRUCTION.read_text(encoding="utf-8")
