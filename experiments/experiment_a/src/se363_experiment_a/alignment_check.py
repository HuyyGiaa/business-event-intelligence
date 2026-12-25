"""Round-trip every model-specific adapter on all Train and Dev articles (never Test):

character spans -> model-specific labels -> character spans

Checks (raising on any violated invariant; losses inherent to a representation are counted, not hidden):
exact offsets and Unicode surface (``text[start:end]``), full coverage of every field by words and windows,
special tokens and length limits of each encoder, subword-to-word alignment, window merging, entity
boundary conflicts, GLiNER span representability, the A0 JSON policy ceiling, and Qwen chunk boundaries."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from se363_experiment_a.adapters.qwen_json import policy_report, policy_round_trip
from se363_experiment_a.adapters.subwords import SubwordEncoder
from se363_experiment_a.adapters.word_tagging import FieldDoc, RegexSegmenter, VnCoreNLPSegmenter, build_docs
from se363_experiment_a.bio import TAGS, bio_to_spans
from se363_experiment_a.data import load_repo
from se363_experiment_a.runs import outputs_root, utc_now
from se363_experiment_a.windows import merge_window_tags, owner_windows

PHOBERT = ("vinai/phobert-base", "ce23bbd954438fd5299906435183a8f9c93d009a", 256)
XLMR = ("FacebookAI/xlm-roberta-base", "e73636d4f797dec63c3081bb6ed5c7b0bb3f2089", 512)
GLINER = ("urchade/gliner_multi-v2.1", "443d26d654e0324125a96bebd8e796c14ff2efe6")
QWEN_TOKENIZER = "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"


def check_surface(docs: list[FieldDoc], dataset: Any) -> None:
    for d in docs:
        assert d.text == dataset.articles[d.article_id].text(d.field), "field text changed"
        for w in d.words:
            assert 0 <= w.start < w.end <= len(d.text), "word offset out of range"


def window_round_trip(docs: list[FieldDoc], encoder: SubwordEncoder) -> dict[str, Any]:
    """Gold tags through windows (as if predicted) and back: merging must reproduce the document tags."""
    windows = encoder.encode(docs)
    per_doc: dict[int, list] = {}
    for w in windows:
        assert w.input_ids[0] == encoder.cls_id and w.input_ids[-1] == encoder.sep_id, "special tokens"
        assert len(w.input_ids) <= encoder.max_length, "window too long"
        assert len(w.first_index) == len(w.window) and all(0 < i < len(w.input_ids) - 1 for i in w.first_index)
        assert w.first_index == sorted(set(w.first_index)), "subword alignment not monotonic"
        per_doc.setdefault(w.doc_index, []).append(w)
    mismatched = 0
    for d, doc in enumerate(docs):
        if not doc.words:
            assert d not in per_doc
            continue
        ws = per_doc[d]
        owner_windows([w.window for w in ws], len(doc.words))  # raises if a word is uncovered
        merged = merge_window_tags([w.window for w in ws], [[TAGS[t] for t in w.labels] for w in ws], len(doc.words))
        if bio_to_spans(doc.words, merged) != bio_to_spans(doc.words, doc.tags):
            mismatched += 1
    return {**encoder.report(), "window_merge_mismatched_documents": mismatched}


def qwen_chunk_check(root: Path, dataset: Any, ids: list[str]) -> dict[str, Any]:
    """A0 chunk plans with the real Qwen3 tokenizer: full coverage (asserted by the planner) and the gold
    target of every chunk round-tripped inside its window."""
    from se363_baseline.config import load_config
    from se363_baseline.runner import plan_article
    from transformers import AutoTokenizer

    from se363_experiment_a.data import RepoPaths

    tok = AutoTokenizer.from_pretrained(root / QWEN_TOKENIZER)
    config = load_config(RepoPaths(root).baseline_config, root)
    system = config.prompt_text("a0")

    def count(text: str) -> int:
        return len(tok(text, add_special_tokens=False)["input_ids"])

    chunks = multi = gold = rec = 0
    for aid in ids:
        art, ref = dataset.articles[aid], dataset.references[aid]
        plan = plan_article(art, count, system, config, "a0")
        chunks += len(plan.chunks)
        multi += len(plan.chunks) > 1
        content_gold = {m.key() for m in ref.entities if m.field == "clean_content"}
        covered = set()
        for c in plan.chunks:
            rt = policy_round_trip(art, ref, (c.start, c.end))
            covered |= {k for k in content_gold if c.start <= k[1] and k[2] <= c.end} - set(rt["lost"])
        gold += len(content_gold)
        rec += len(covered & content_gold)
    return {
        "articles": len(ids),
        "chunks": chunks,
        "multi_chunk_articles": multi,
        "content_gold_spans": gold,
        "content_spans_recovered_in_some_chunk": rec,
        "rate": round(rec / gold, 6) if gold else None,
        "text_budget_note": "same planner, prompt and context window as A00",
    }


def run_alignment_check(root: Path, out: Path | None = None) -> dict[str, Any]:
    from transformers import AutoTokenizer

    from se363_experiment_a.pipeline import VNCORENLP_COMMIT, segmentation_cache_path

    ds = load_repo(root)
    out = out or outputs_root(root) / "_alignment" / utc_now().replace(":", "")
    out.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {
        "generated_at": utc_now(),
        "splits": {"train": len(ds.train_ids), "dev": len(ds.dev_ids)},
        "test_loaded": False,
        "checks": {},
    }
    lost_dir = out / "lost_spans"
    lost_dir.mkdir()
    for split in ("train", "dev"):
        ids = ds.ids(split)
        regex_docs, regex_rep = build_docs(ds, ids, RegexSegmenter())
        vn = VnCoreNLPSegmenter(
            root / f"data/models/vncorenlp/{VNCORENLP_COMMIT}/VnCoreNLP-1.2.jar", segmentation_cache_path(root)
        )
        vn_docs, vn_rep = build_docs(ds, ids, vn)
        check_surface(regex_docs, ds)
        check_surface(vn_docs, ds)
        for name, rep in (("regex_words_bio", regex_rep), ("vncorenlp_words_bio", vn_rep)):
            lost = rep.pop("lost_spans")
            (lost_dir / f"{split}_{name}.jsonl").write_text(
                "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lost)
            )
            result["checks"][f"{split}/{name}"] = rep
        pho = SubwordEncoder(AutoTokenizer.from_pretrained(PHOBERT[0], revision=PHOBERT[1]), PHOBERT[2], 32)
        result["checks"][f"{split}/phobert_subword_windows"] = window_round_trip(vn_docs, pho)
        xlmr = SubwordEncoder(AutoTokenizer.from_pretrained(XLMR[0], revision=XLMR[1]), XLMR[2], 64)
        result["checks"][f"{split}/xlmr_subword_windows"] = window_round_trip(regex_docs, xlmr)
        result["checks"][f"{split}/gliner_spans"] = gliner_check(ds, regex_docs, lost_dir / f"{split}_gliner.jsonl")
        result["checks"][f"{split}/qwen_a0_json_policy"] = policy_report(ds, ids)
        result["checks"][f"{split}/qwen_a0_chunks"] = qwen_chunk_check(root, ds, ids)
    summary = {}
    for key, rep in result["checks"].items():
        if "round_trip" in rep:
            summary[key] = {
                "recovered_rate": rep["round_trip"]["recovered_rate"],
                "lost": rep["round_trip"]["lost"],
                "conflicts": rep["bio"]["conflicts"],
            }
        elif "window_merge_mismatched_documents" in rep:
            summary[key] = {
                k: rep[k]
                for k in (
                    "windows",
                    "multi_window_documents",
                    "unk_subword_rate",
                    "words_without_subword",
                    "window_merge_mismatched_documents",
                )
            }
        elif "representable_rate" in rep:
            summary[key] = {k: rep[k] for k in ("representable_rate", "lost_by_cause", "windows")}
        else:
            summary[key] = {
                k: rep.get(k)
                for k in (
                    "recovered_rate",
                    "rate",
                    "extra_spans_from_unlabelled_occurrences",
                    "chunks",
                    "multi_chunk_articles",
                )
                if k in rep
            }
    passed = all(rep.get("window_merge_mismatched_documents", 0) == 0 for rep in result["checks"].values())
    result.update(summary=summary, passed=passed)
    (out / "alignment_report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    result["out_dir"] = str(out)
    return result


def gliner_check(ds: Any, docs: list[FieldDoc], lost_path: Path) -> dict[str, Any]:
    import torch

    from se363_experiment_a.recipes.gliner_ner import GlinerRecipe, load_gliner

    global _GLINER
    try:
        model = _GLINER
    except NameError:
        model = _GLINER = load_gliner(GLINER[0], GLINER[1], torch.device("cpu"))
    labels = {"COMPANY": "company", "PERSON": "person", "LOCATION": "location", "MONEY": "monetary amount"}
    recipe = GlinerRecipe(model, ds, docs, [], [], labels, 0.5, torch.device("cpu"), 8, 8, 32)
    rep = recipe.prepare_training()["train"]
    lost = rep.pop("lost_spans")
    lost_path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lost))
    windows = Counter(len(recipe.windows(d)) for d in docs if d.words)
    rep["windows_per_document"] = dict(sorted(windows.items()))
    rep["subword_budget"] = recipe.subword_budget
    rep["max_words_per_window"] = recipe.max_words
    return rep
