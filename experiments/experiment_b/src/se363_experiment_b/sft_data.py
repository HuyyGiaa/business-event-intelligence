"""Supervised examples for B05 (ViT5) and B06 (Qwen3-4B QLoRA). Nothing is truncated: an example longer than
its limit is an error. Targets follow :mod:`se363_experiment_b.targets` (whole article, or the chunk rule)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from se363_baseline.prompting import render, user_message
from se363_baseline.runner import ChunkPlan
from se363_experiment_a.data import Dataset
from se363_nlp_core.chunking import TextChunk, assert_full_coverage, plan_chunks

from se363_experiment_b.targets import ChunkTargetReport, chunk_targets, events_json
from se363_experiment_b.vit5_tokenizer import encode

QWEN_END = "<|im_end|>"


def _stats(lengths: Sequence[int]) -> dict[str, Any]:
    s = sorted(lengths)
    if not s:
        return {"n": 0}
    pick = lambda p: s[min(len(s) - 1, int(p * len(s)))]  # noqa: E731
    return {"n": len(s), "min": s[0], "p50": s[len(s) // 2], "p95": pick(0.95), "max": s[-1], "total": sum(s)}


def qwen_examples(
    dataset: Dataset,
    ids: Sequence[str],
    plans: Mapping[str, ChunkPlan],
    system: str,
    tokenize: Callable[[str], list[int]],
    n_ctx: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One example per B0 chunk: the B01 request (B0 system prompt + B0 user message of the chunk) and the
    reference JSON of the chunk; loss on the answer (JSON + ``<|im_end|>``) only."""
    out, report, lengths, answers = [], ChunkTargetReport(), [], []
    for aid in ids:
        art, ref = dataset.articles[aid], dataset.references[aid]
        plan = plans[aid]
        targets, rep = chunk_targets(art, ref, plan.chunks)
        report.add(rep)
        for chunk, events in zip(plan.chunks, targets, strict=True):
            p_ids = tokenize(render(system, user_message(art, chunk, len(plan.chunks))))
            a_ids = tokenize(events_json(events) + QWEN_END)
            n = len(p_ids) + len(a_ids)
            if n > n_ctx:
                raise ValueError(f"{aid} chunk {chunk.index}: {n} tokens > n_ctx {n_ctx} (no truncation)")
            out.append(
                {
                    "article_id": aid,
                    "chunk_index": chunk.index,
                    "input_ids": p_ids + a_ids,
                    "labels": [-100] * len(p_ids) + a_ids,
                }
            )
            lengths.append(n)
            answers.append(len(a_ids))
    return out, {
        "examples": len(out),
        "articles": len(ids),
        "sequence_tokens": _stats(lengths),
        "answer_tokens": _stats(answers),
        "chunk_targets": report.as_dict(),
    }


def vit5_source(title: str, content: str) -> str:
    return f"{title}\n{content}"


def vit5_chunks(dataset: Dataset, aid: str, tok: Any, window: int, overlap: int | None) -> list[TextChunk]:
    """Full document (``overlap is None``: one chunk, must fit ``window``) or the 2,048/128 fallback: content
    chunked with the baseline planner so that title + chunk + ``</s>`` fits the window."""
    art = dataset.articles[aid]
    if overlap is None:
        return [TextChunk(0, 0, len(art.clean_content))]
    budget = window - len(encode(tok, art.title + "\n"))  # includes </s>
    count = lambda t: len(tok.encode(t, add_special_tokens=False).ids)  # noqa: E731
    chunks = plan_chunks(art.clean_content, count, budget, overlap)
    assert_full_coverage(art.clean_content, chunks)
    return chunks


def vit5_examples(
    dataset: Dataset,
    ids: Sequence[str],
    tok: Any,
    window: int,
    overlap: int | None,
    max_target: int,
    with_targets: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    out, report, src_len, tgt_len = [], ChunkTargetReport(), [], []
    for aid in ids:
        art = dataset.articles[aid]
        chunks = vit5_chunks(dataset, aid, tok, window, overlap)
        if with_targets:
            targets, rep = chunk_targets(art, dataset.references[aid], chunks)
            report.add(rep)
        for k, chunk in enumerate(chunks):
            src = encode(tok, vit5_source(art.title, art.clean_content[chunk.start : chunk.end]))
            if len(src) > window:
                raise ValueError(f"{aid} chunk {k}: {len(src)} source tokens > window {window} (no truncation)")
            ex = {
                "article_id": aid,
                "chunk_index": k,
                "chunk_start": chunk.start,
                "chunk_end": chunk.end,
                "n_chunks": len(chunks),
                "source_ids": src,
            }
            if with_targets:
                tgt = encode(tok, events_json(targets[k]))
                if len(tgt) > max_target:
                    raise ValueError(f"{aid} chunk {k}: {len(tgt)} target tokens > {max_target}")
                ex["target_ids"] = tgt
                tgt_len.append(len(tgt))
            out.append(ex)
            src_len.append(len(src))
    rep = {
        "examples": len(out),
        "articles": len(ids),
        "window": window,
        "overlap": overlap,
        "source_tokens": _stats(src_len),
    }
    if with_targets:
        rep.update(target_tokens=_stats(tgt_len), chunk_targets=report.as_dict())
    return out, rep
