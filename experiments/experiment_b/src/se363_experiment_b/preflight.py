"""CPU preflight of Experiment B (no GPU, no Test): builds the Train-only assets and audits everything that can
be checked before renting a GPU.

``build_assets``: inner split, ViT5 added characters, B02 fixed demos, B03 retrieval table (inner-val and Dev
targets), A06 COMPANY candidates on Dev. ``audit``: ViT5 tokenizer round trip, SFT example lengths, chunk
plans identical to B00, B02/B03/B07 context budgets with the real prompts, budget plan."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from se363_experiment_a.data import Dataset, load_repo, repo_root

from se363_experiment_b import data as data_mod
from se363_experiment_b import demos as demos_mod
from se363_experiment_b import inner_split, ner_candidates, prompting
from se363_experiment_b import vit5_tokenizer as vt
from se363_experiment_b.budget import check_plan, load_campaign
from se363_experiment_b.runner import b0_config, b0_plans
from se363_experiment_b.targets import article_target

QWEN = "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"
VIT5 = "data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
RECORD_MANIFEST = "data/phase3/annotations/v0.4-cumulative-1150/record_manifest.jsonl"
B00_RAW = "data/phase3/initial_baseline/dev_vllm_bf16/b0_raw_outputs.jsonl"


def hf_snapshot(repo: str, revision: str | None = None) -> Path:
    base = Path.home() / ".cache/huggingface/hub" / f"models--{repo.replace('/', '--')}" / "snapshots"
    snaps = sorted(base.iterdir())
    if revision:
        return base / revision
    if len(snaps) != 1:
        raise FileNotFoundError(f"expected one cached snapshot of {repo}, found {len(snaps)}")
    return snaps[0]


def qwen_tokenizer(root: Path) -> Any:
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(str(root / QWEN))


def dist(values: Sequence[float]) -> dict[str, Any]:
    s = sorted(values)
    if not s:
        return {"n": 0}
    pick = lambda p: s[min(len(s) - 1, int(p * len(s)))]  # noqa: E731
    return {
        "n": len(s),
        "min": s[0],
        "mean": round(statistics.mean(s), 1),
        "p50": statistics.median(s),
        "p95": pick(0.95),
        "p99": pick(0.99),
        "max": s[-1],
    }


# --------------------------------------------------------------------------------------------- assets


def build_assets(root: Path | None = None, log: Any = print) -> dict[str, Any]:
    root = root or repo_root()
    ds = load_repo(root)
    out_dir = data_mod.assets_dir(root)
    summary: dict[str, Any] = {}

    split = inner_split.build(ds)
    summary["inner_split"] = data_mod.write_asset(out_dir, data_mod.INNER_SPLIT, split)
    inner_train, inner_val = split["inner_train"], split["inner_val"]
    log(f"inner split: {len(inner_train)} / {len(inner_val)} (cost {split['cost']})")

    base = vt.released(root / VIT5)
    train = ds.ids("train")
    texts = [f"{ds.articles[a].title}\n{ds.articles[a].clean_content}" for a in train]
    texts += [article_target(ds.references[a]) for a in train]
    unk = vt.unk_characters(base, texts)
    summary["vit5_tokens"] = data_mod.write_asset(
        out_dir,
        data_mod.VIT5_TOKENS,
        {
            "source": "Train text (title + clean_content) and Train target JSON only",
            "base": "VietAI/vit5-base@2209a38d735ede63e88f5aa52bcdc11a05a37b85",
            "added_characters": sorted(unk),
            "frequency_in_train": {c: unk[c] for c in sorted(unk)},
            "prepend_scheme": "first",
        },
    )
    log(f"ViT5 added characters: {len(unk)}")

    tok = qwen_tokenizer(root)
    count = lambda t: len(tok(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    flagged = demos_mod.flagged_ids(root / RECORD_MANIFEST)
    pool_inner = [a for a in inner_train if a not in flagged]
    pool_train = [a for a in train if a not in flagged]
    lengths = {a: demos_mod.demo_tokens(ds, a, count) for a in pool_train}
    fixed, info = demos_mod.select_fixed(ds, pool_inner, lengths)
    e5_dir, xlmr_dir = hf_snapshot(demos_mod.E5_REPO, demos_mod.E5_REVISION), hf_snapshot(demos_mod.XLMR_REPO)
    emb_ids = train + ds.ids("dev")
    matrix = demos_mod.e5_embeddings(ds, emb_ids, e5_dir, xlmr_dir)
    emb = dict(zip(emb_ids, matrix, strict=True))
    np.save(out_dir / "e5_embeddings_train_dev.npy", matrix)
    retrieval = {
        "inner_val": demos_mod.retrieve(ds, inner_val, pool_inner, emb, lengths, fixed[0]),
        "dev": demos_mod.retrieve(ds, ds.ids("dev"), pool_train, emb, lengths, fixed[0]),
    }
    summary["demos"] = data_mod.write_asset(
        out_dir,
        data_mod.DEMOS,
        {
            "b02_fixed": {"demos": fixed, **info, "rule": "see se363_experiment_b.demos"},
            "b03_retrieval": retrieval,
            "flagged_excluded": len(flagged & set(train)),
            "embedding": {
                "model": f"{demos_mod.E5_REPO}@{demos_mod.E5_REVISION}",
                "tokenizer": f"{demos_mod.XLMR_REPO} (snapshot {xlmr_dir.name})",
                "input": "query: title\\nclean_content, first 512 tokens, mean pooling, L2",
                "ids": len(emb_ids),
            },
        },
    )
    log(f"demos: B02 {fixed}")

    cands = ner_candidates.build(root, ds.ids("dev"))
    summary["ner_candidates"] = data_mod.write_asset(out_dir, data_mod.NER_CANDIDATES, cands)
    return summary


# --------------------------------------------------------------------------------------------- audits


def b00_chunk_plan_check(root: Path, ds: Dataset, count: Any) -> dict[str, Any]:
    """The B0 plan recomputed by Experiment B equals the chunk coordinates of the B00 raw outputs (Dev)."""
    from se363_nlp_core.io import iter_jsonl

    ref: dict[str, list[tuple[int, int]]] = {}
    for r in iter_jsonl(root / B00_RAW):
        ref.setdefault(r["article_id"], []).append((r["chunk_index"], r["chunk_start"], r["chunk_end"]))
    plans = b0_plans(root, [ds.articles[a] for a in ds.ids("dev")], count)
    diff = [a for a, p in plans.items() if sorted(ref.get(a, [])) != [(c.index, c.start, c.end) for c in p.chunks]]
    return {
        "dev_articles": len(plans),
        "identical_to_b00": len(plans) - len(diff),
        "different": len(diff),
        "chunked_articles": sum(len(p.chunks) > 1 for p in plans.values()),
    }


def context_audit(root: Path, ds: Dataset, tok: Any, demos: dict[str, Any], cands: dict[str, Any]) -> dict[str, Any]:
    """Longest rendered prompt + output budget per method with the real prompts, Train (inner-val) and Dev."""
    from se363_baseline.prompting import render, user_message

    from se363_experiment_b.ner_candidates import chunk_names

    count = lambda t: len(tok(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    cfg = b0_config(root)
    out_budget = cfg.generation.max_tokens["b0"]
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    p1 = prompting.B07_PASS1.read_text(encoding="utf-8")
    p2 = prompting.B07_PASS2.read_text(encoding="utf-8")
    cand_t = prompting.B07_CANDIDATES.read_text(encoding="utf-8")
    hint = prompting.B04_HINT.read_text(encoding="utf-8")
    res: dict[str, Any] = {}
    for split in ("inner_val", "dev"):
        ids = demos["b03_retrieval"][split].keys()
        arts = [ds.articles[a] for a in ids]
        plans = b0_plans(root, arts, count)
        lens: dict[str, list[int]] = {k: [] for k in ("B01", "B02", "B03", "B04", "B07_pass1", "B07_pass2_worst")}
        fixed_turns = [
            prompting.demo_turn(ds.articles[d], article_target(ds.references[d])) for d in demos["b02_fixed"]["demos"]
        ]
        for a in arts:
            plan = plans[a.article_id]
            n = len(plan.chunks)
            r_turns = [
                prompting.demo_turn(ds.articles[d], article_target(ds.references[d]))
                for d in demos["b03_retrieval"][split][a.article_id]["demos"]
            ]
            for chunk in plan.chunks:
                u = user_message(a, chunk, n)
                lens["B01"].append(count(render(system, u)) + out_budget)
                lens["B02"].append(count(prompting.render_with_demos(system, fixed_turns, u)) + out_budget)
                lens["B03"].append(count(prompting.render_with_demos(system, r_turns, u)) + out_budget)
                if split == "dev":
                    names = chunk_names(cands["articles"][a.article_id], chunk)
                    lens["B04"].append(count(render(system, prompting.b04_user(a, chunk, n, names, hint))) + out_budget)
                lens["B07_pass1"].append(count(render(p1, u)) + out_budget)
                # worst case: the candidate block as long as the whole pass-1 output budget
                empty = count(render(p2, prompting.b07_pass2_user(a, chunk, n, [], cand_t)))
                lens["B07_pass2_worst"].append(empty + out_budget + out_budget)
        res[split] = {k: dist(v) for k, v in lens.items() if v}
    n_ctx = {"B01": 8192, "B02": 16384, "B03": 16384, "B04": 8192, "B07_pass1": 16384, "B07_pass2_worst": 16384}
    res["fits"] = {k: all(res[s][k]["max"] <= n_ctx[k] for s in ("inner_val", "dev") if k in res[s]) for k in n_ctx}
    res["would_fit_8192"] = {
        k: all(res[s][k]["max"] <= 8192 for s in ("inner_val", "dev") if k in res[s]) for k in n_ctx
    }
    res["n_ctx"] = n_ctx
    res["note"] = "prompt tokens + max_tokens 1536 (B07 pass 2: + 1536 more for a worst-case candidate block)"
    return res


def vit5_audit(
    root: Path, ds: Dataset, added: list[str], inner_train: list[str], inner_val: list[str]
) -> dict[str, Any]:
    from se363_experiment_b.sft_data import vit5_examples

    base = vt.released(root / VIT5)
    tok = vt.extended(root / VIT5, added)
    train = ds.ids("train")
    rt = vt.roundtrip_audit(base, tok, ds.articles, ds.references, train, article_target)
    full, full_rep = vit5_examples(ds, train, tok, 4096, None, 1536)
    fb, fb_rep = vit5_examples(ds, train, tok, 2048, 128, 1536)
    dev_src = [len(vt.encode(tok, f"{ds.articles[a].title}\n{ds.articles[a].clean_content}")) for a in ds.ids("dev")]
    from se363_experiment_b.recipes.vit5_sft import length_batches

    inner_full = [e for e in full if e["article_id"] in set(inner_train)]
    batches = {bt: len(length_batches(inner_full, bt, None)) for bt in (8192, 16384, 32768)}
    padded = sum(
        len(b) * max(len(inner_full[i]["source_ids"]) for i in b) for b in length_batches(inner_full, 16384, None)
    )
    return {
        "added_characters": len(added),
        "vocab_size_extended": tok.get_vocab_size(),
        "roundtrip": rt["counts"],
        "roundtrip_problem_examples": rt["problem_examples_without_text"][:20],
        "full_document_4096": full_rep,
        "fallback_2048_128": fb_rep,
        "dev_source_tokens_text_only": dist(dev_src),
        "dev_over_4096": sum(x > 4096 for x in dev_src),
        "inner_train_batches_per_epoch_by_batch_tokens": batches,
        "inner_train_padding_ratio_at_16384": round(padded / max(1, sum(len(e["source_ids"]) for e in inner_full)), 4),
        "inner_val_examples": sum(1 for e in full if e["article_id"] in set(inner_val)),
    }


def qwen_sft_audit(root: Path, ds: Dataset, tok: Any, inner_train: list[str], inner_val: list[str]) -> dict[str, Any]:
    from se363_experiment_b.sft_data import qwen_examples

    tokenize = lambda t: tok(t, add_special_tokens=False)["input_ids"]  # noqa: E731
    count = lambda t: len(tokenize(t))  # noqa: E731
    train = ds.ids("train")
    plans = b0_plans(root, [ds.articles[a] for a in train], count)
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    out = {}
    for name, ids in (("inner_train", inner_train), ("inner_val", inner_val), ("train", train)):
        _, rep = qwen_examples(ds, ids, plans, system, tokenize, 8192)
        out[name] = rep
    a08_tps = 4776420 / 2231.4  # tokens/s measured in A08 (Experiment A), same model, quantisation, LoRA, batch
    out["a08_throughput_tokens_per_s"] = round(a08_tps, 1)
    for name in ("inner_train", "train"):
        out[f"estimated_epoch_minutes_{name}"] = round(out[name]["sequence_tokens"]["total"] / a08_tps / 60, 1)
    out["estimated_val_minutes_inner_val"] = round(out["inner_val"]["sequence_tokens"]["total"] / (3 * a08_tps) / 60, 1)
    return out


def audit(root: Path | None = None, log: Any = print) -> dict[str, Any]:
    root = root or repo_root()
    ds = load_repo(root)
    inner_train, inner_val, split = data_mod.load_inner_split(ds, root)
    demos = data_mod.read_asset(data_mod.DEMOS, root)
    cands = data_mod.read_asset(data_mod.NER_CANDIDATES, root)
    added = data_mod.read_asset(data_mod.VIT5_TOKENS, root)["added_characters"]
    tok = qwen_tokenizer(root)
    count = lambda t: len(tok(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    report: dict[str, Any] = {"test_opened": False, "split_used": "train (+ dev text/A06 Dev predictions where stated)"}
    report["inner_split"] = {
        k: split[k]
        for k in ("seed", "targets", "cost", "groups", "statistics", "inner_train_ids_sha256", "inner_val_ids_sha256")
    }
    log("chunk plans vs B00 ...")
    report["chunk_plan_vs_b00"] = b00_chunk_plan_check(root, ds, count)
    log("demos ...")
    fixed = demos["b02_fixed"]
    report["demos"] = {
        "b02_fixed": {
            "demos": fixed["demos"],
            "demo_tokens": fixed["demo_tokens"],
            "total_tokens": fixed["total_tokens"],
            "events": [len(ds.references[d].events) for d in fixed["demos"]],
            "types": [sorted({e.event_type for e in ds.references[d].events}) for d in fixed["demos"]],
            "groups": [ds.groups[d] for d in fixed["demos"]],
            "in_inner_train": [d in set(inner_train) for d in fixed["demos"]],
        },
        "b03": {
            s: {
                "targets": len(t),
                "demo_tokens": dist([v["demo_tokens"] for v in t.values()]),
                "top_cosine": dist([v["cosine"][-1] for v in t.values()]),
                "same_group_violations": sum(
                    ds.groups[d] == ds.groups[a] for a, v in t.items() for d in v["demos"][1:]
                ),
                "self_demo_violations": sum(a in v["demos"] for a, v in t.items()),
                "inner_val_demo_from_inner_val": sum(d in set(inner_val) for a, v in t.items() for d in v["demos"])
                if s == "inner_val"
                else None,
            }
            for s, t in demos["b03_retrieval"].items()
        },
    }
    report["ner_candidates"] = {
        "dev_articles": len(cands["articles"]),
        "company_mentions": sum(len(v) for v in cands["articles"].values()),
        "articles_without_company": sum(not v for v in cands["articles"].values()),
        "source_sha256": cands["source_file_sha256"],
    }
    log("context budgets ...")
    report["context"] = context_audit(root, ds, tok, demos, cands)
    log("ViT5 tokenizer ...")
    report["vit5"] = vit5_audit(root, ds, added, inner_train, inner_val)
    log("Qwen SFT examples ...")
    report["qwen_sft"] = qwen_sft_audit(root, ds, tok, inner_train, inner_val)
    report["budget_plan"] = check_plan(load_campaign())
    report["event_type_counts_train"] = dict(
        Counter(e.event_type for a in ds.ids("train") for e in ds.references[a].events)
    )
    return report


def write_report(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )


# --------------------------------------------------------------------------------------------- Test access


TEST_READS = [
    {
        "file": "data/phase3/splits/v1/test.jsonl",
        "content": "Test article ids and group ids only",
        "by": "se363_experiment_a.data.load_repo (assert_no_test_articles guard), pack_gpu_bundle.py, this audit",
        "use": "prove that no requested / packed id is a Test id",
    },
    {
        "file": "data/phase3/dataset/articles.jsonl (Silver snapshot, 1,150 articles)",
        "content": "all articles incl. the 115 Test articles",
        "by": "se363_nlp_core.io.load_articles inside load_repo (same as Experiment A)",
        "use": "parsed in memory; only Train/Dev ids are kept; no Test text is used, written or shipped",
    },
    {
        "file": "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl (1,150 reference annotations)",
        "content": "all annotations incl. Test",
        "by": "se363_nlp_core.io.load_annotations inside load_repo (same as Experiment A)",
        "use": "parsed in memory; only Train/Dev kept",
    },
    {
        "file": "data/phase3/annotations/v0.4-cumulative-1150/record_manifest.jsonl",
        "content": "per-record annotation metadata (ids, hashes, review flags) for all 1,150 records; no text",
        "by": "se363_experiment_b.demos.flagged_ids",
        "use": "set of flagged ids, intersected with Train only",
    },
]


def test_access_audit(root: Path | None = None) -> dict[str, Any]:
    """Every Experiment B artifact checked against the Test id list: no Test id anywhere."""
    root = root or repo_root()
    ds = load_repo(root)
    test_ids = {
        json.loads(x)["article_id"] for x in (root / "data/phase3/splits/v1/test.jsonl").read_text().splitlines() if x
    }
    train, dev = ds.ids("train"), ds.ids("dev")
    demos = data_mod.read_asset(data_mod.DEMOS, root)
    emb = np.load(data_mod.assets_dir(root) / "e5_embeddings_train_dev.npy")
    emb_ids = train + dev  # order used by build_assets
    pools = {
        "b02_fixed": set(demos["b02_fixed"]["demos"]),
        "b03_inner_val_targets": set(demos["b03_retrieval"]["inner_val"]),
        "b03_dev_targets": set(demos["b03_retrieval"]["dev"]),
        "b03_demo_ids": {d for t in demos["b03_retrieval"].values() for v in t.values() for d in v["demos"]},
    }
    out: dict[str, Any] = {
        "test_ids": len(test_ids),
        "train_dev_ids": len(train) + len(dev),
        "embedding_cache": {
            "rows": int(emb.shape[0]),
            "ids_recorded_in_demos_asset": demos["embedding"]["ids"],
            "equals_train_plus_dev": int(emb.shape[0]) == len(train) + len(dev) == demos["embedding"]["ids"],
            "test_ids_in_cache": len(set(emb_ids) & test_ids),
        },
        "retrieval_pools": {
            k: {
                "ids": len(v),
                "test_ids": len(v & test_ids),
                "dev_ids_as_demo": len(v & set(dev)) if k in ("b02_fixed", "b03_demo_ids") else None,
            }
            for k, v in pools.items()
        },
    }
    texts = {}
    for name in (data_mod.INNER_SPLIT, data_mod.DEMOS, data_mod.NER_CANDIDATES, data_mod.VIT5_TOKENS):
        texts[f"assets/{name}"] = (data_mod.assets_dir(root) / name).read_text(encoding="utf-8")
    bundle = root / "data/phase3/experiment_b/gpu_bundle/train_dev_v1"
    if bundle.exists():
        for f in sorted(bundle.rglob("*.json*")):
            texts[f"bundle/{f.relative_to(bundle)}"] = f.read_text(encoding="utf-8")
        b_ids = {json.loads(x)["article_id"] for x in (bundle / "articles.jsonl").read_text().splitlines() if x}
        out["gpu_bundle"] = {
            "articles": len(b_ids),
            "test_ids": len(b_ids & test_ids),
            "equals_train_plus_dev": b_ids == set(train) | set(dev),
        }
    out["files_scanned"] = {k: sum(t in v for t in test_ids) for k, v in texts.items()}
    out["test_ids_found_anywhere"] = (
        sum(out["files_scanned"].values())
        + out["embedding_cache"]["test_ids_in_cache"]
        + sum(v["test_ids"] for v in out["retrieval_pools"].values())
        + out.get("gpu_bundle", {}).get("test_ids", 0)
    )
    out["test_reads"] = TEST_READS
    out["test_inference_or_scoring"] = "never (no Experiment B command reads Test text; DataB.ids('test') raises)"
    return out
