"""Experiment B design audit: Train-only token lengths (Qwen3-4B, ViT5-base), reference output sizes,
evidence positions relative to ViT5 windows. Read-only; writes one JSON summary to argv[1]."""

from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

from transformers import AutoTokenizer

ROOT = Path("/home/huyy-giaa/Develop/business-event-intelligence")
sys.path.insert(0, str(ROOT / "experiments/nlp_core/src"))
from se363_nlp_core.chunking import plan_chunks  # noqa: E402
from se363_nlp_core.evidence import ground_excerpt  # noqa: E402
from se363_nlp_core.io import load_annotations, load_articles  # noqa: E402

QWEN = ROOT / "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"
VIT5 = ROOT / "data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
B0_PROMPT = ROOT / "experiments/initial_baseline/prompts/b0_events_v1.md"
TEMPLATE = (
    "<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n"
    "<|im_start|>assistant\n<think>\n\n</think>\n\n"
)


def q(values: list[float]) -> dict:
    s = sorted(values)
    pick = lambda p: s[min(len(s) - 1, int(p * len(s)))]  # noqa: E731
    return {"n": len(s), "min": s[0], "p50": st.median(s), "p90": pick(0.9), "p95": pick(0.95),
            "p99": pick(0.99), "max": s[-1], "mean": round(st.mean(s), 1)}


def main() -> None:
    articles = load_articles(ROOT / "data/phase3/dataset/articles.jsonl")
    refs = load_annotations(ROOT / "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl")
    train = [json.loads(x)["article_id"] for x in open(ROOT / "data/phase3/splits/v1/train.jsonl")]
    qt = AutoTokenizer.from_pretrained(str(QWEN))
    from tokenizers import Tokenizer
    vt = Tokenizer.from_file(str(VIT5 / "tokenizer.json"))
    qn = lambda t: len(qt(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    vn = lambda t: len(vt.encode(t, add_special_tokens=True).ids)  # noqa: E731
    system = B0_PROMPT.read_text(encoding="utf-8").strip()
    sys_tokens = qn(TEMPLATE.format(system=system, user=""))
    out: dict = {"train_articles": len(train), "qwen_b0_scaffold_tokens": sys_tokens}
    rows = []
    for aid in train:
        a, r = articles[aid], refs[aid]
        target = json.dumps({"events": [{"event_type": e.event_type, "participants": list(e.participants),
                                         "evidence": list(e.evidence)} for e in r.events]},
                            ensure_ascii=False)
        doc = f"TITLE:\n{a.title}\n\nCLEAN_CONTENT (complete):\n{a.clean_content}"
        q_content = qn(a.clean_content)
        q_chunks = len(plan_chunks(a.clean_content, qn, 3000, 200)) if q_content > 3000 else 1
        v_in = vn(f"{a.title}\n{a.clean_content}")
        # ViT5 token offset of the end of each event's furthest evidence (content field, title counts as 0)
        last_pos = []
        for e in r.events:
            ends = []
            for ex in e.evidence:
                span = ground_excerpt(a, ex)
                if span is None:
                    continue
                prefix = a.title + "\n" + (a.clean_content[: span.end] if span.field == "clean_content" else "")
                ends.append(vn(prefix))
            if ends:
                last_pos.append(max(ends))
        rows.append({"chars": len(a.clean_content), "q_doc": qn(doc), "q_content": q_content,
                     "q_chunks": q_chunks, "q_target": qn(target), "v_in": v_in, "v_target": vn(target),
                     "n_events": len(r.events), "v_evidence_end": last_pos})
    for key in ("chars", "q_doc", "q_content", "q_target", "v_in", "v_target"):
        out[key] = q([x[key] for x in rows])
    out["qwen_articles_over_3000_content_tokens"] = sum(x["q_content"] > 3000 for x in rows)
    out["qwen_chunk_count_distribution"] = {str(k): sum(x["q_chunks"] == k for x in rows)
                                            for k in sorted({x["q_chunks"] for x in rows})}
    out["qwen_full_prompt_b0_single_pass"] = q([sys_tokens + x["q_doc"] for x in rows])
    out["qwen_sft_sequence_tokens"] = q([sys_tokens + x["q_doc"] + x["q_target"] for x in rows])
    for lim in (512, 1024, 2048, 4096, 8192, 12288, 16384):
        out[f"qwen_sft_seq_le_{lim}"] = sum(sys_tokens + x["q_doc"] + x["q_target"] <= lim for x in rows)
    for lim in (512, 1024, 2048, 4096):
        out[f"vit5_input_le_{lim}"] = sum(x["v_in"] <= lim for x in rows)
        evs = [p for x in rows for p in x["v_evidence_end"]]
        out[f"vit5_events_evidence_within_first_{lim}"] = f"{sum(p <= lim for p in evs)}/{len(evs)}"
    for lim in (256, 512, 768, 1024):
        out[f"vit5_target_le_{lim}"] = sum(x["v_target"] <= lim for x in rows)
    # zero-event / short Train candidates for the fixed demonstrations (token sizes only)
    zero = sorted(x["q_doc"] for x in rows if x["n_events"] == 0)
    out["qwen_zero_event_doc_tokens"] = q(zero)
    multi = sorted(x["q_doc"] + x["q_target"] for x in rows if x["n_events"] >= 2)
    out["qwen_multi_event_doc_plus_target_tokens"] = q(multi)
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
