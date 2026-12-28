"""COMPANY candidates for B04 from the frozen A06 model (GLiNER fine-tuned, Experiment A Selected Model).

Only Dev predictions exist (A06 was trained on all of Train, so Train predictions would be in-sample; D3).
The run's ``SHA256SUMS`` and the prediction file digest are checked before use. For one chunk the hint lists
the distinct COMPANY texts predicted in the title and inside the chunk, in order of first appearance."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_experiment_a.runs import verify_checksums
from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.io import iter_jsonl, sha256_file

A06_RUN = "experiments/outputs/experiment_a/A06_gliner_finetuned/run_20261225T091335Z-s2-7a45f4f5-full"
A06_DEV_SHA256 = "ae78006b"  # prefix recorded in the Experiment A final report; full digest kept in the asset


def build(root: Path, dev_ids: Sequence[str]) -> dict[str, Any]:
    run = root / A06_RUN
    bad = verify_checksums(run)
    if bad:
        raise ValueError(f"A06 run checksums differ: {bad}")
    path = run / "predictions/dev_predictions.jsonl"
    digest = sha256_file(path)
    if not digest.startswith(A06_DEV_SHA256):
        raise ValueError(f"A06 Dev predictions digest {digest[:12]} differs from the recorded {A06_DEV_SHA256}")
    rows = {str(r["article_id"]): r for r in iter_jsonl(path)}
    if set(rows) != set(dev_ids):
        raise ValueError("A06 Dev predictions do not cover exactly the Dev ids")
    out = {}
    for aid in dev_ids:
        ents = [e for e in rows[aid]["entities"] if e["label"] == "COMPANY"]
        out[aid] = sorted(
            ({"field": e["field"], "start": e["start"], "end": e["end"], "text": e["text"]} for e in ents),
            key=lambda e: (e["field"] != "title", e["start"]),
        )
    return {
        "source_run": A06_RUN,
        "source_file_sha256": digest,
        "model": "A06 GLiNER fine-tuned (Experiment A Selected Model), threshold 0.5",
        "split": "dev",
        "note": "A06 Dev predictions were produced after A06 epoch selection on Dev (D3)",
        "articles": out,
    }


def chunk_names(mentions: Sequence[Mapping[str, Any]], chunk: TextChunk) -> list[str]:
    names: list[str] = []
    for m in mentions:
        inside = m["field"] == "title" or (chunk.start <= m["start"] and m["end"] <= chunk.end)
        if inside and m["text"] not in names:
            names.append(m["text"])
    return names
