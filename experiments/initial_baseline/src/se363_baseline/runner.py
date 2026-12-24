"""Resumable A0/B0 inference and deterministic post-processing (raw response -> prediction).

Raw responses are the checkpoint: one JSONL record per (task, article, chunk), keyed by a hash of the
inference fingerprint and the chunk coordinates. A resumed run reuses matching records and refuses a
checkpoint written under a different fingerprint. Predictions are rebuilt from raw responses, so the
post-processing is reproducible without the model.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from se363_nlp_core.alignment import align_entities, merge_mentions
from se363_nlp_core.chunking import TextChunk, assert_full_coverage, plan_chunks
from se363_nlp_core.contracts import Article, Event
from se363_nlp_core.evidence import dedupe_events, ground_excerpt, span_overlap
from se363_nlp_core.io import dumps_line, iter_jsonl
from se363_nlp_core.parsing import ParseError, extract_json_object, parse_entities, parse_events

from se363_baseline.backend import Backend
from se363_baseline.config import BaselineConfig
from se363_baseline.prompting import render, scaffold_tokens, user_message

LOG = logging.getLogger("se363.baseline.runner")


class CheckpointMismatch(RuntimeError):
    """An existing checkpoint was produced with a different inference configuration."""


def chunk_key(fingerprint: str, task: str, article_id: str, chunk: TextChunk) -> str:
    raw = f"{fingerprint}|{task}|{article_id}|{chunk.index}|{chunk.start}|{chunk.end}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class CheckpointStore:
    """Append-only JSONL store of raw responses for one task."""

    def __init__(self, path: Path, fingerprint: str) -> None:
        self.path = path
        self.fingerprint = fingerprint
        self.records: dict[str, dict[str, Any]] = {}
        if path.exists():
            for row in iter_jsonl(path):
                if row.get("inference_fingerprint") != fingerprint:
                    raise CheckpointMismatch(
                        f"{path} holds responses from another configuration; use a new output directory"
                    )
                if row["key"] in self.records:
                    raise CheckpointMismatch(f"duplicate checkpoint key in {path}")
                self.records[row["key"]] = row

    def get(self, key: str) -> dict[str, Any] | None:
        return self.records.get(key)

    def append(self, row: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(dumps_line(row) + "\n")
            handle.flush()
        self.records[row["key"]] = row


@dataclass(frozen=True)
class ChunkPlan:
    chunks: list[TextChunk]
    text_budget: int
    content_tokens: int
    scaffold_tokens: int


def plan_article(
    article: Article, count: Callable[[str], int], system: str, config: BaselineConfig, task: str
) -> ChunkPlan:
    """Chunk clean_content so that every rendered prompt plus the output budget fits the context."""
    scaffold = scaffold_tokens(count, system, article)
    available = (
        config.runtime.n_ctx
        - scaffold
        - config.generation.max_tokens[task]
        - config.chunking.safety_margin_tokens
    )
    budget = min(config.chunking.max_text_tokens, available)
    if budget <= 2 * config.chunking.overlap_tokens:
        raise ValueError(f"{article.article_id}: no room for article text in the context window")
    content_tokens = count(article.clean_content)
    chunks = plan_chunks(article.clean_content, count, budget, config.chunking.overlap_tokens)
    assert_full_coverage(article.clean_content, chunks)
    return ChunkPlan(chunks, budget, content_tokens, scaffold)


OOM_MARKERS = ("out of memory", "outofmemory", "cuda error: out of memory")


def is_oom(message: str) -> bool:
    lowered = message.lower().replace(" ", "")
    return any(m.replace(" ", "") in lowered for m in OOM_MARKERS)


def run_task(
    config: BaselineConfig,
    backend: Backend,
    articles: Sequence[Article],
    task: str,
    store: CheckpointStore,
    run_id: str,
    session_id: str = "session",
) -> list[dict[str, Any]]:
    """Generate (or reuse) raw responses for every chunk of every article; never raises on a model error.

    All chunks still missing from the checkpoint are submitted in batches of ``backend.batch_size``
    requests (vLLM schedules a batch concurrently; llama.cpp runs it request by request). Each finished
    batch is appended to the checkpoint before the next one starts. Rows are returned in article/chunk
    order whatever the batch order was.
    """
    system = config.prompt_text(task)
    prompt_sha = config.prompt_sha256(task)
    max_tokens = config.generation.max_tokens[task]
    ordered_keys: list[str] = []
    pending: list[tuple[dict[str, Any], str]] = []
    for article in articles:
        plan = plan_article(article, backend.count_tokens, system, config, task)
        for chunk in plan.chunks:
            key = chunk_key(store.fingerprint, task, article.article_id, chunk)
            ordered_keys.append(key)
            if store.get(key) is not None:
                continue
            prompt = render(system, user_message(article, chunk, len(plan.chunks)))
            base: dict[str, Any] = {
                "key": key,
                "run_id": run_id,
                "inference_fingerprint": store.fingerprint,
                "task": task,
                "article_id": article.article_id,
                "chunk_index": chunk.index,
                "chunk_start": chunk.start,
                "chunk_end": chunk.end,
                "n_chunks": len(plan.chunks),
                "content_chars": len(article.clean_content),
                "content_tokens": plan.content_tokens,
                "text_budget_tokens": plan.text_budget,
                "prompt_sha256": prompt_sha,
                "rendered_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            }
            pending.append((base, prompt))
    LOG.info(
        "%s: %d chunks, %d reused from checkpoint, %d to generate (batch size %d)",
        task,
        len(ordered_keys),
        len(ordered_keys) - len(pending),
        len(pending),
        backend.batch_size,
    )
    started = time.perf_counter()
    size = max(1, backend.batch_size)
    for b, offset in enumerate(range(0, len(pending), size)):
        batch = pending[offset : offset + size]
        batch_start = time.perf_counter()
        try:
            generations: list[Any] = backend.generate_batch([p for _, p in batch], task, max_tokens)
            failure = None
        except Exception as exc:  # recorded as inference failures; the articles stay in the denominator
            generations = [None] * len(batch)
            failure = (f"{type(exc).__name__}: {exc}", traceback.format_exc(limit=3))
        wall = round(time.perf_counter() - batch_start, 3)
        for (base, _), gen in zip(batch, generations, strict=True):
            row = dict(
                base, session_id=session_id, batch_index=b, batch_requests=len(batch), batch_wall_s=wall
            )
            if gen is None:
                assert failure is not None
                row.update(
                    raw_text="",
                    prompt_tokens=None,
                    completion_tokens=0,
                    finish_reason="error",
                    latency_s=None,
                    timing=None,
                    error=failure[0],
                    traceback=failure[1],
                    oom=is_oom(failure[0]),
                )
            else:
                row.update(
                    raw_text=gen.text,
                    prompt_tokens=gen.prompt_tokens,
                    completion_tokens=gen.completion_tokens,
                    finish_reason=gen.finish_reason,
                    latency_s=gen.latency_s,
                    timing=gen.timing,
                    error=gen.error,
                    oom=bool(gen.error) and is_oom(gen.error),
                )
            store.append(row)
        LOG.info(
            "%s batch %d: %d requests in %.1fs (%d/%d generated, elapsed %.0fs)",
            task,
            b,
            len(batch),
            wall,
            min(offset + size, len(pending)),
            len(pending),
            time.perf_counter() - started,
        )
    return [dict(store.get(k) or {}) for k in ordered_keys]


# ---------------------------------------------------------------- post-processing (no model needed)


def _chunk_rows(rows: Sequence[Mapping[str, Any]], task: str) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        if row["task"] == task:
            grouped.setdefault(row["article_id"], []).append(row)
    for chunk_list in grouped.values():
        chunk_list.sort(key=lambda r: r["chunk_index"])
    return grouped


def _decode(row: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if row.get("error"):
        return None, "inference_error"
    if row.get("finish_reason") == "length":
        # A response cut at the output budget is a structured-output failure even if a prefix parses.
        return None, "truncated_at_max_tokens"
    try:
        return extract_json_object(str(row["raw_text"])), None
    except ParseError:
        return None, "invalid_json"


def postprocess_a0(article: Article, chunk_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    mentions = []
    failures: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    totals = {
        "returned": 0,
        "unaligned": 0,
        "field_corrected": 0,
        "label_conflicts": 0,
        "duplicates": 0,
        "overlap_dropped_within_chunk": 0,
    }
    unaligned: list[dict[str, str]] = []
    for row in chunk_rows:
        payload, failure = _decode(row)
        if failure is None:
            try:
                parsed = parse_entities(payload or {})
            except ParseError:
                failure = "schema_mismatch"
        if failure is not None:
            failures.append({"chunk_index": row["chunk_index"], "reason": failure})
            continue
        invalid.extend(parsed.invalid)
        windows = {"title": (0, len(article.title)), "clean_content": (row["chunk_start"], row["chunk_end"])}
        kept, report = align_entities(article, parsed.candidates, windows)
        mentions.extend(kept)
        invalid.extend(report.invalid)
        unaligned.extend(report.unaligned)
        totals["returned"] += report.returned
        totals["unaligned"] += len(report.unaligned)
        totals["field_corrected"] += report.field_corrected
        totals["label_conflicts"] += len(report.label_conflicts)
        totals["duplicates"] += report.duplicates
        totals["overlap_dropped_within_chunk"] += report.overlap_dropped
    merged, dropped = merge_mentions(mentions)
    totals["overlap_dropped_in_merge"] = dropped
    totals["invalid"] = len(invalid)
    status = "ok" if not failures else ("failed" if len(failures) == len(chunk_rows) else "partial")
    return {
        "article_id": article.article_id,
        "status": status,
        "n_chunks": len(chunk_rows),
        "entities": [m_dict(m) for m in merged],
        "chunk_failures": failures,
        "invalid_items": invalid,
        "unaligned_items": unaligned,
        "alignment": totals,
    }


def m_dict(mention: Any) -> dict[str, Any]:
    return {
        "field": mention.field,
        "start": mention.start,
        "end": mention.end,
        "label": mention.label,
        "text": mention.text,
    }


def _norm_name(name: str) -> str:
    return " ".join(name.casefold().split())


def merge_chunk_events(article: Article, per_chunk: Sequence[Sequence[Event]]) -> tuple[list[Event], int]:
    """Merge events found in different (overlapping) chunks: same type, same participant set and
    overlapping grounded evidence -> one event with the union of evidence. Events within a chunk are
    never merged with each other."""
    merged: list[tuple[int, Event]] = []
    folded = 0
    for chunk_index, events in enumerate(per_chunk):
        for event in events:
            spans = [s for s in (ground_excerpt(article, e) for e in event.evidence) if s]
            parts = frozenset(_norm_name(p) for p in event.participants)
            target = None
            for i, (other_chunk, other) in enumerate(merged):
                if other_chunk == chunk_index or other.event_type != event.event_type:
                    continue
                if frozenset(_norm_name(p) for p in other.participants) != parts:
                    continue
                other_spans = [s for s in (ground_excerpt(article, e) for e in other.evidence) if s]
                if any(span_overlap(a, b) > 0 for a in spans for b in other_spans):
                    target = i
                    break
            if target is None:
                merged.append((chunk_index, event))
            else:
                other_chunk, other = merged[target]
                evidence = tuple(dict.fromkeys((*other.evidence, *event.evidence)))
                merged[target] = (other_chunk, Event(other.event_type, other.participants, evidence))
                folded += 1
    return [e for _, e in merged], folded


def postprocess_b0(article: Article, chunk_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    per_chunk: list[list[Event]] = []
    exact_duplicates = 0
    for row in chunk_rows:
        payload, failure = _decode(row)
        if failure is None:
            try:
                parsed = parse_events(payload or {})
            except ParseError:
                failure = "schema_mismatch"
        if failure is not None:
            failures.append({"chunk_index": row["chunk_index"], "reason": failure})
            per_chunk.append([])
            continue
        invalid.extend(parsed.invalid)
        kept, dropped = dedupe_events(parsed.events)
        exact_duplicates += dropped
        per_chunk.append(kept)
    events, folded = merge_chunk_events(article, per_chunk)
    out_events = []
    for event in events:
        grounding = []
        for excerpt in event.evidence:
            span = ground_excerpt(article, excerpt)
            grounding.append(
                None
                if span is None
                else {"field": span.field, "start": span.start, "end": span.end, "method": span.method}
            )
        out_events.append(
            {
                "event_type": event.event_type,
                "participants": list(event.participants),
                "evidence": list(event.evidence),
                "evidence_grounding": grounding,
            }
        )
    status = "ok" if not failures else ("failed" if len(failures) == len(chunk_rows) else "partial")
    return {
        "article_id": article.article_id,
        "status": status,
        "n_chunks": len(chunk_rows),
        "events": out_events,
        "chunk_failures": failures,
        "invalid_items": invalid,
        "exact_duplicates_removed": exact_duplicates,
        "cross_chunk_merged": folded,
    }


def build_predictions(
    articles: Sequence[Article], rows: Sequence[Mapping[str, Any]], task: str
) -> list[dict[str, Any]]:
    grouped = _chunk_rows(rows, task)
    post = postprocess_a0 if task == "a0" else postprocess_b0
    out = []
    for article in articles:
        chunk_rows = grouped.get(article.article_id)
        if not chunk_rows:
            raise RuntimeError(f"no raw response for {task} {article.article_id}")
        out.append(post(article, chunk_rows))
    return out


def write_jsonl_strict(path: Path, rows: Sequence[Mapping[str, Any]], force: bool = False) -> None:
    """Write rows; refuse to replace an existing file with different content unless ``force``."""
    text = "".join(dumps_line(dict(r)) + "\n" for r in rows)
    if path.exists() and path.read_text(encoding="utf-8") != text and not force:
        raise FileExistsError(f"{path} exists with different content")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json_strict(path: Path, value: Any, force: bool = False) -> None:
    text = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != text and not force:
        raise FileExistsError(f"{path} exists with different content")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
