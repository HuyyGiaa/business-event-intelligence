"""Target JSON of an article or of one chunk, shared by B05 (ViT5), B06 (Qwen QLoRA) and the few-shot demos.

Chunk rule (fixed before any training, also for the ViT5 2,048/128 fallback): an event belongs to a chunk
when at least one of its evidence excerpts occurs inside the chunk (an excerpt found in the title counts as
inside every chunk, since the title is shown with every chunk); it keeps **only** the excerpts that occur
inside the chunk. No excerpt from outside a chunk is ever put into that chunk's target, and no excerpt is
rewritten. An event none of whose excerpts can be placed in any chunk is dropped and counted."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.contracts import Article, ArticleAnnotation, Event
from se363_nlp_core.evidence import ground_excerpt_all


def events_json(events: Sequence[Event]) -> str:
    return json.dumps(
        {
            "events": [
                {"event_type": e.event_type, "participants": list(e.participants), "evidence": list(e.evidence)}
                for e in events
            ]
        },
        ensure_ascii=False,
    )


def article_target(reference: ArticleAnnotation) -> str:
    return events_json(reference.events)


def excerpt_in_chunk(article: Article, excerpt: str, chunk: TextChunk) -> bool:
    for span in ground_excerpt_all(article, excerpt):
        if span.field == "title" or (chunk.start <= span.start and span.end <= chunk.end):
            return True
    return False


@dataclass
class ChunkTargetReport:
    events: int = 0
    events_split_over_chunks: int = 0  # placed in >= 2 chunks with different excerpt subsets
    events_dropped_unplaceable: int = 0
    excerpts_dropped_unplaceable: int = 0
    chunks_with_empty_target: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)

    def add(self, other: ChunkTargetReport) -> None:
        for name in (
            "events",
            "events_split_over_chunks",
            "events_dropped_unplaceable",
            "excerpts_dropped_unplaceable",
            "chunks_with_empty_target",
        ):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.details.extend(other.details)

    def as_dict(self) -> dict[str, int]:
        return {k: v for k, v in self.__dict__.items() if k != "details"}


def chunk_targets(
    article: Article, reference: ArticleAnnotation, chunks: Sequence[TextChunk]
) -> tuple[list[list[Event]], ChunkTargetReport]:
    """Per-chunk event lists under the rule above. A single chunk covering the whole content keeps the
    reference unchanged (every excerpt is in the document)."""
    report = ChunkTargetReport(events=len(reference.events))
    if len(chunks) == 1 and chunks[0].start == 0 and chunks[0].end == len(article.clean_content):
        return [list(reference.events)], report
    per_chunk: list[list[Event]] = [[] for _ in chunks]
    for k, event in enumerate(reference.events):
        placed = 0
        subsets = set()
        for i, chunk in enumerate(chunks):
            inside = tuple(x for x in event.evidence if excerpt_in_chunk(article, x, chunk))
            if inside:
                per_chunk[i].append(Event(event.event_type, event.participants, inside))
                placed += 1
                subsets.add(inside)
        unplaceable = [x for x in event.evidence if not any(excerpt_in_chunk(article, x, c) for c in chunks)]
        report.excerpts_dropped_unplaceable += len(unplaceable)
        if placed == 0:
            report.events_dropped_unplaceable += 1
            report.details.append({"article_id": article.article_id, "event_index": k, "reason": "unplaceable"})
        elif len(subsets) > 1:
            report.events_split_over_chunks += 1
            report.details.append({"article_id": article.article_id, "event_index": k, "reason": "split"})
    report.chunks_with_empty_target = sum(1 for events in per_chunk if not events)
    return per_chunk, report
