"""Read-only CPU audit (Train only). Part A: recompute A08 SFT example lengths with the Experiment A code.
Part B: Experiment B length/chunking audit with pinned Qwen3-4B and ViT5-base tokenizers. Writes JSON to argv[1]."""

from __future__ import annotations

import json
import statistics as st
import sys
import tomllib
from pathlib import Path

ROOT = Path("/home/huyy-giaa/Develop/business-event-intelligence")
QWEN = ROOT / "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"
VIT5 = ROOT / "data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
A08_RUN = ROOT / "experiments/outputs/experiment_a/A08_qwen3_lora/run_20261224T143632Z-s319-24767fe6-full"
SCRATCH = Path(sys.argv[1]).parent

from se363_baseline.config import load_config  # noqa: E402
from se363_baseline.prompting import render, user_message  # noqa: E402
from se363_baseline.runner import plan_article  # noqa: E402
from se363_experiment_a.data import load_repo  # noqa: E402
from se363_experiment_a.qwen import sft_examples  # noqa: E402
from se363_nlp_core.chunking import plan_chunks  # noqa: E402
from se363_nlp_core.evidence import ground_excerpt  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402


def dist(values: list[int]) -> dict:
    s = sorted(values)
    pick = lambda p: s[min(len(s) - 1, int(p * len(s)))]  # noqa: E731
    return {"n": len(s), "min": s[0], "mean": round(st.mean(s), 1), "p50": st.median(s), "p90": pick(0.9),
            "p95": pick(0.95), "p99": pick(0.99), "max": s[-1]}


def over(values: list[int]) -> dict:
    return {f">{m}": sum(v > m for v in values) for m in (512, 1024, 2048, 4096)}


def local_baseline_config(prompt_a0: Path) -> Path:
    """B0/A00 vLLM config with repo-local data paths and (for A08) the run's own A0 prompt."""
    src = ROOT / "experiments/initial_baseline/configs/baseline_v1_vllm.toml"
    text = src.read_text(encoding="utf-8")
    raw = tomllib.loads(text)
    text = text.replace(f'a0 = "{raw["prompts"]["a0"]}"', f'a0 = "{prompt_a0}"')
    text = text.replace(f'b0 = "{raw["prompts"]["b0"]}"',
                        f'b0 = "{ROOT / "experiments/initial_baseline" / raw["prompts"]["b0"]}"')
    text = text.replace(f'articles = "{raw["data"]["articles"]}"', 'articles = "data/phase3/dataset/articles.jsonl"')
    out = SCRATCH / "audit_baseline_config.toml"
    out.write_text(text, encoding="utf-8")
    return out


def main() -> None:
    ds = load_repo(ROOT)
    train = ds.train_ids
    qt = AutoTokenizer.from_pretrained(str(QWEN))
    qn = lambda t: len(qt(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    vt = Tokenizer.from_file(str(VIT5 / "tokenizer.json"))
    vn = lambda t, special=True: len(vt.encode(t, add_special_tokens=special).ids)  # noqa: E731
    out: dict = {"split": "train", "articles": len(train), "test_opened": False}

    # ---- Part A: A08 SFT examples, recomputed with Experiment A's own builder and the run's prompt
    cfg = load_config(local_baseline_config(A08_RUN / "inputs/prompt_a0.md"), ROOT)
    examples, report = sft_examples(cfg, qt, ds, train)
    stored = json.loads((A08_RUN / "metrics/sft_examples.json").read_text())["train"]
    out["A08_recomputed_report"] = report
    out["A08_matches_stored_sft_examples_json"] = all(report[k] == stored[k] for k in stored)
    p_len = [sum(1 for x in e["labels"] if x == -100) for e in examples]
    a_len = [sum(1 for x in e["labels"] if x != -100) for e in examples]
    out["A08_prompt_tokens"] = dist(p_len)
    out["A08_answer_tokens"] = dist(a_len)
    out["A08_total_tokens"] = dist([p + a for p, a in zip(p_len, a_len, strict=True)])
    out["A08_optimizer_steps_per_epoch_batch1_accum16"] = -(-len(examples) // 16)

    # ---- Part B: Experiment B
    system_b0 = cfg.prompt_text("b0")
    b0_prompts, b0_chunks = [], []
    q_in, q_tgt, v_in, v_tgt = [], [], [], []
    for aid in train:
        a, r = ds.articles[aid], ds.references[aid]
        plan = plan_article(a, qn, system_b0, cfg, "b0")
        b0_chunks.append(len(plan.chunks))
        for ch in plan.chunks:
            b0_prompts.append(qn(render(system_b0, user_message(a, ch, len(plan.chunks)))))
        target = json.dumps({"events": [{"event_type": e.event_type, "participants": list(e.participants),
                                         "evidence": list(e.evidence)} for e in r.events]}, ensure_ascii=False)
        q_in.append(qn(f"{a.title}\n{a.clean_content}"))
        q_tgt.append(qn(target))
        v_in.append(vn(f"{a.title}\n{a.clean_content}"))
        v_tgt.append(vn(target))
    out["qwen_input_title_content"] = dist(q_in) | {"over": over(q_in)}
    out["qwen_target_json"] = dist(q_tgt)
    out["vit5_input_title_content_with_eos"] = dist(v_in) | {"over": over(v_in)}
    out["vit5_target_json_with_eos"] = dist(v_tgt)
    out["b0_rendered_prompt_tokens_per_request"] = dist(b0_prompts) | {"over": over(b0_prompts)}
    out["b0_scaffold_tokens_system_template_empty_article"] = qn(render(system_b0, ""))
    out["b0_chunks"] = {"samples": sum(b0_chunks), "articles_chunked": sum(c > 1 for c in b0_chunks),
                        "max_chunks": max(b0_chunks), "config": "3000 content tokens / 200 overlap (B0)"}

    # ViT5 window audit: input = title + "\n" + content chunk + </s>; content budget = window - title part
    vit5 = {}
    for window, overlap in ((512, 64), (1024, 128), (2048, 128)):
        samples = 0
        zero_target_chunks = 0
        ev_total = ev_multi = ev_unplaceable = ex_cross = 0
        for aid in train:
            a, r = ds.articles[aid], ds.references[aid]
            budget = window - vn(a.title + "\n")  # includes </s>
            chunks = plan_chunks(a.clean_content, lambda t: vn(t, False), budget, overlap)
            samples += len(chunks)
            covered = [0] * len(chunks)
            for e in r.events:
                ev_total += 1
                spans = [s for s in (ground_excerpt(a, x) for x in e.evidence) if s]
                content = [s for s in spans if s.field == "clean_content"]
                inside = []
                for i, c in enumerate(chunks):
                    if all(c.start <= s.start and s.end <= c.end for s in content):
                        inside.append(i)
                for s in content:
                    if not any(c.start <= s.start and s.end <= c.end for c in chunks):
                        ex_cross += 1
                if not inside:
                    ev_multi += 1
                    if not any(any(c.start <= s.start and s.end <= c.end for c in chunks) for s in content):
                        ev_unplaceable += 1
                else:
                    covered[inside[0]] += 1
            zero_target_chunks += sum(1 for k in covered if k == 0)
        vit5[f"window_{window}_overlap_{overlap}"] = {
            "samples_after_chunking": samples,
            "chunks_without_any_fully_contained_event": zero_target_chunks,
            "events_total": ev_total,
            "events_whose_evidence_is_not_contained_in_one_chunk": ev_multi,
            "of_which_no_excerpt_fits_any_chunk": ev_unplaceable,
            "evidence_excerpts_crossing_every_chunk_boundary": ex_cross,
        }
    out["vit5_chunking_audit"] = vit5
    out["vit5_chunking_note"] = ("content chunked with se363_nlp_core.plan_chunks (paragraph/sentence units) using "
                                 "the ViT5 tokenizer; title repeated in every chunk and treated as inside every "
                                 "chunk; window/overlap values are audit settings, not a decided strategy")
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
