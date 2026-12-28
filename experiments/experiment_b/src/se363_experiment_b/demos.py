"""Demonstrations for B02 (three fixed) and B03 (one shared zero-event demo + two retrieved), decided on CPU
before any GPU run, from Train only.

Pool: inner-train articles without review flags in the record manifest. The fixed demos are drawn from
inner-train so the same three are valid for the inner-val preflight and for Dev. B03 draws its two retrieved
demos from inner-train for an inner-val target and from the whole Train for a Dev target; never from the
target's leakage group, never the shared zero-event demo.

Rules (deterministic; ties broken by article_id):
* demo 1 (shared by B02 and B03): zero-event article whose demo turn length is closest to the median demo
  turn length of the pool;
* demo 2: article with >= 2 events of >= 2 different types, closest to the median;
* demo 3: article with an event whose participant list is empty, closest to the median, in a leakage group
  different from demos 1 and 2.
Every demo turn (B0 user message of the complete article + reference JSON) is at most ``MAX_DEMO_TOKENS``
Qwen3 tokens, so three demos are at most ``MAX_TOTAL_TOKENS`` for both B02 and B03 (D5).

B03 similarity: ``intfloat/multilingual-e5-base`` mean-pooled, L2-normalised embedding of
``"query: " + title + "\\n" + clean_content`` (first 512 tokens), cosine; the two most similar candidates
within the token limit, ordered so that the most similar demo comes last (closest to the target)."""

from __future__ import annotations

import statistics
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from se363_experiment_a.data import Dataset
from se363_nlp_core.io import iter_jsonl

from se363_experiment_b.prompting import demo_turn
from se363_experiment_b.targets import article_target

MAX_DEMO_TOKENS = 1600
MAX_TOTAL_TOKENS = 4800
E5_REPO = "intfloat/multilingual-e5-base"
E5_REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
# The e5 snapshot in the local cache has no tokenizer files; multilingual-e5-base is initialised from
# xlm-roberta-base and uses its SentencePiece vocabulary (250,002 ids, checked against the e5 config).
XLMR_REPO = "FacebookAI/xlm-roberta-base"


def flagged_ids(record_manifest: Path) -> set[str]:
    return {str(r["article_id"]) for r in iter_jsonl(record_manifest) if r.get("review_flags")}


def demo_tokens(dataset: Dataset, aid: str, count: Callable[[str], int]) -> int:
    user, answer = demo_turn(dataset.articles[aid], article_target(dataset.references[aid]))
    return count(user) + count(answer)


def _closest(cands: Sequence[str], lengths: Mapping[str, int], median: float) -> str:
    return sorted(cands, key=lambda a: (abs(lengths[a] - median), a))[0]


def select_fixed(dataset: Dataset, pool: Sequence[str], lengths: Mapping[str, int]) -> tuple[list[str], dict[str, Any]]:
    fits = [a for a in pool if lengths[a] <= MAX_DEMO_TOKENS]
    median = statistics.median(lengths[a] for a in pool)
    refs = dataset.references
    zero = [a for a in fits if not refs[a].events]
    multi = [a for a in fits if len(refs[a].events) >= 2 and len({e.event_type for e in refs[a].events}) >= 2]
    d1 = _closest(zero, lengths, median)
    d2 = _closest([a for a in multi if dataset.groups[a] != dataset.groups[d1]], lengths, median)
    used = {dataset.groups[d1], dataset.groups[d2]}
    empty = [a for a in fits if any(not e.participants for e in refs[a].events) and dataset.groups[a] not in used]
    d3 = _closest(empty, lengths, median)
    info = {
        "pool_articles": len(pool),
        "pool_median_demo_tokens": median,
        "candidates": {"zero_event": len(zero), "multi_event_multi_type": len(multi), "empty_participants": len(empty)},
        "demo_tokens": {d: lengths[d] for d in (d1, d2, d3)},
        "total_tokens": lengths[d1] + lengths[d2] + lengths[d3],
    }
    return [d1, d2, d3], info


def e5_embeddings(dataset: Dataset, ids: Sequence[str], e5_dir: Path, tokenizer_dir: Path) -> np.ndarray:
    import torch
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(tokenizer_dir))
    model = AutoModel.from_pretrained(str(e5_dir))
    if model.config.vocab_size != len(tok):
        raise ValueError(f"e5 vocab {model.config.vocab_size} != tokenizer {len(tok)}")
    model.eval()
    out = []
    with torch.no_grad():
        for start in range(0, len(ids), 16):
            batch = [
                f"query: {dataset.articles[a].title}\n{dataset.articles[a].clean_content}"
                for a in ids[start : start + 16]
            ]
            enc = tok(batch, max_length=512, truncation=True, padding=True, return_tensors="pt")
            hidden = model(**enc).last_hidden_state
            mask = enc["attention_mask"].unsqueeze(-1).float()
            emb = (hidden * mask).sum(1) / mask.sum(1)
            out.append(torch.nn.functional.normalize(emb, dim=-1).numpy())
    return np.concatenate(out)


def retrieve(
    dataset: Dataset,
    targets: Sequence[str],
    pool: Sequence[str],
    emb: Mapping[str, np.ndarray],
    lengths: Mapping[str, int],
    shared: str,
    k: int = 2,
) -> dict[str, dict[str, Any]]:
    pool_ok = [a for a in pool if a != shared and lengths[a] <= MAX_DEMO_TOKENS]
    matrix = np.stack([emb[a] for a in pool_ok])
    out = {}
    for t in targets:
        sims = matrix @ emb[t]
        order = sorted(range(len(pool_ok)), key=lambda i: (-float(sims[i]), pool_ok[i]))
        chosen = []
        for i in order:
            a = pool_ok[i]
            if a == t or dataset.groups[a] == dataset.groups[t]:
                continue
            chosen.append((a, round(float(sims[i]), 6)))
            if len(chosen) == k:
                break
        total = lengths[shared] + sum(lengths[a] for a, _ in chosen)
        if total > MAX_TOTAL_TOKENS:
            raise ValueError(f"{t}: demo budget {total} > {MAX_TOTAL_TOKENS}")
        out[t] = {
            "demos": [shared] + [a for a, _ in reversed(chosen)],  # most similar last
            "cosine": [s for _, s in reversed(chosen)],
            "demo_tokens": total,
        }
    return out
