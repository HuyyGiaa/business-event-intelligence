"""Prompt rendering for Qwen3 chat format in non-thinking mode, and output JSON schemas."""

from __future__ import annotations

import json

from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, FIELDS, Article

# Qwen3's chat template with enable_thinking=False renders an empty think block in the assistant turn;
# we render the same string directly so the mode does not depend on the GGUF template engine.
_TEMPLATE = (
    "<|im_start|>system\n{system}<|im_end|>\n"
    "<|im_start|>user\n{user}<|im_end|>\n"
    "<|im_start|>assistant\n<think>\n\n</think>\n\n"
)
STOP = ["<|im_end|>", "<|endoftext|>"]


def user_message(article: Article, chunk: TextChunk, n_chunks: int) -> str:
    """Article text for one chunk. The title is shown in every chunk; titles are short."""
    content = article.clean_content[chunk.start : chunk.end]
    if n_chunks == 1:
        part = "CLEAN_CONTENT (complete):"
    else:
        part = (
            f"CLEAN_CONTENT part {chunk.index + 1} of {n_chunks} "
            f"(characters {chunk.start}-{chunk.end} of {len(article.clean_content)}):"
        )
    return f"TITLE:\n{article.title}\n\n{part}\n{content}"


def render(system: str, user: str) -> str:
    return _TEMPLATE.format(system=system.strip(), user=user)


def scaffold_tokens(count, system: str, article: Article) -> int:  # noqa: ANN001 - counter protocol
    """Tokens of the full prompt with empty content (system + title + labels)."""
    empty = Article(article.article_id, article.source, article.title, "", article.published_at)
    return count(render(system, user_message(empty, TextChunk(0, 0, 0), 2)))


A0_SCHEMA = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "label": {"enum": list(ENTITY_LABELS)},
                    "field": {"enum": list(FIELDS)},
                },
                "required": ["text", "label", "field"],
            },
        }
    },
    "required": ["entities"],
}

B0_SCHEMA = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "event_type": {"enum": list(EVENT_TYPES)},
                    "participants": {"type": "array", "items": {"type": "string"}},
                    "evidence": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                },
                "required": ["event_type", "participants", "evidence"],
            },
        }
    },
    "required": ["events"],
}

SCHEMAS = {"a0": A0_SCHEMA, "b0": B0_SCHEMA}


def schema_json(task: str) -> str:
    return json.dumps(SCHEMAS[task], ensure_ascii=False)
