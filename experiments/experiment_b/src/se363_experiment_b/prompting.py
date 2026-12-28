"""Prompts of B01-B07 on top of the Initial Baseline renderer (Qwen3 chat format, non-thinking mode).

* B01, B06: exactly the B0 request (``render(system_b0, user_message(...))``); the system prompt file is
  byte-identical to ``b0_events_v1.md``.
* B02, B03: the same system prompt and final user message, preceded by demonstration turns (user = a complete
  Train article in the B0 user format, assistant = its reference JSON). Nothing else changes.
* B04: the B0 request with a COMPANY-candidate hint appended to the user message.
* B07: pass 1 (evidence candidates) and pass 2 (typed events from numbered candidates); both show the same
  chunk of the article as B01.

The chunk plan of every method is the B0 plan (B0 system prompt, n_ctx 8192), computed once per article."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from se363_baseline.prompting import B0_SCHEMA, render, user_message
from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.contracts import Article

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
B01_PROMPT = PROMPTS / "b01_events_v1.md"
B04_HINT = PROMPTS / "b04_ner_candidates_v1.md"
B07_PASS1 = PROMPTS / "b07_pass1_v1.md"
B07_PASS2 = PROMPTS / "b07_pass2_v1.md"
B07_CANDIDATES = PROMPTS / "b07_pass2_candidates_v1.md"

P1_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"evidence": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
                "required": ["evidence"],
            },
        }
    },
    "required": ["candidates"],
}
SCHEMAS = {"b0": B0_SCHEMA, "b07p1": P1_SCHEMA, "b07p2": B0_SCHEMA}


def full_chunk(article: Article) -> TextChunk:
    return TextChunk(0, 0, len(article.clean_content))


def render_with_demos(system: str, demos: Sequence[tuple[str, str]], user: str) -> str:
    """Qwen3 chat with prior (user, assistant) turns. History assistant turns carry no think block (the Qwen3
    template drops reasoning from earlier turns); the final assistant turn opens with the empty think block of
    non-thinking mode, exactly as :func:`se363_baseline.prompting.render`."""
    head = render(system, user)
    if not demos:
        return head
    prefix = f"<|im_start|>system\n{system.strip()}<|im_end|>\n"
    turns = "".join(f"<|im_start|>user\n{u}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>\n" for u, a in demos)
    assert head.startswith(prefix)
    return prefix + turns + head[len(prefix) :]


def demo_turn(article: Article, target_json: str) -> tuple[str, str]:
    return user_message(article, full_chunk(article), 1), target_json


def candidate_list(names: Sequence[str]) -> str:
    return "\n".join(f"- {n}" for n in names) if names else "(none)"


def b04_user(article: Article, chunk: TextChunk, n_chunks: int, names: Sequence[str], hint: str) -> str:
    return user_message(article, chunk, n_chunks) + "\n\n" + hint.format(candidates=candidate_list(names))


def b07_pass2_user(
    article: Article, chunk: TextChunk, n_chunks: int, candidates: Sequence[Sequence[str]], template: str
) -> str:
    lines = []
    for k, evidence in enumerate(candidates, start=1):
        quoted = " | ".join(f'"{x}"' for x in evidence)
        lines.append(f"[{k}] {quoted}")
    body = "\n".join(lines) if lines else "(none)"
    return user_message(article, chunk, n_chunks) + "\n\n" + template.format(candidates=body)
