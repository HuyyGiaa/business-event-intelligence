"""The one Test evaluation of Experiment B, gated by a frozen evaluation manifest (Experiment A's pattern; the
Test loaders, split digests and the text-only Test bundle are Experiment A's functions, reused unchanged).

Order (only after the owner approved the Dev selection):

1. ``freeze``: written once (``outputs/experiment_b/_final/frozen_evaluation_manifest.json`` + ``.sha256``). It pins
   for every Test system (B00, the selected prompting system, the selected SFT system) the run, its checksums,
   the baseline inference fingerprint, the method (variant, prompt digests), the seed, the SFT variant of the
   official pair and its model artifact (SHA256SUMS digest + passed reload verification), the evaluator version
   and the Test split digests. A selection report must say ``decided_on = "dev"`` and ``test_seen = false``.
2. ``test-assets`` (local, CPU): what a method needs about Test text besides the article itself: B03 retrieval
   (e5 of the Test text against the Train pool), B04 A06 COMPANY candidates (Experiment A frozen Test run).
3. ``test-bundle``: Test article text only (no labels), for the GPU.
4. ``test-predict``: predictions of one frozen system; refuses anything that differs from the manifest; never
   loads reference labels. ``test-score``: eval-v3, local.

Outputs: ``_final/test/<ID>/`` (``metrics/`` versioned; ``predictions/`` not)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_experiment_a.data import Dataset, RepoPaths, load_dataset, load_repo
from se363_experiment_a.final_test import (
    TEST_BUNDLE_MANIFEST,
    FrozenManifestError,
    load_test_articles,
    load_test_references,
    split_digests,
    test_ids,
    write_test_bundle,
)
from se363_experiment_a.runs import git_state, utc_now, verify_checksums
from se363_nlp_core.io import iter_jsonl, sha256_file

from se363_experiment_b import prompting
from se363_experiment_b.runs import SOURCE_DIRS, outputs_root

__all__ = [
    "FrozenManifestError",
    "TEST_BUNDLE_MANIFEST",
    "freeze",
    "load_frozen",
    "prepare_test_assets",
    "predict",
    "score",
    "write_test_bundle",
]

FROZEN_NAME = "frozen_evaluation_manifest.json"
PROMPTING = ("B01", "B02", "B03", "B04", "B07")
SFT = ("B05", "B06")
MAX_TEST_SYSTEMS = 3  # B00 + selected prompting + selected SFT (Test reserve of the budget)


def final_dir(root: Path) -> Path:
    return outputs_root(root) / "_final"


def test_assets_dir(root: Path) -> Path:
    return Path(os.environ.get("SE363_TEST_ASSETS", root / "data/phase3/experiment_b/test_assets"))


def _rel(root: Path, path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(root.resolve())) if path.is_relative_to(root.resolve()) else str(path)


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n", "utf-8")


def method_spec(eid: str, cfg: Mapping[str, Any]) -> dict[str, Any]:
    """The prompt files of a method (digests), as frozen."""
    variant = {"B00": "zero_shot", "B05": "sft", "B06": "sft"}.get(eid) or cfg["method"]["variant"]
    files = {"system": prompting.B01_PROMPT}
    if variant == "ner_assisted":
        files["hint"] = prompting.B04_HINT
    if variant == "evidence_first":
        files.update(pass1=prompting.B07_PASS1, pass2=prompting.B07_PASS2, pass2_template=prompting.B07_CANDIDATES)
    return {"variant": variant, "prompts_sha256": {k: sha256_file(p) for k, p in files.items()}}


def baseline_config_for(root: Path, eid: str, cfg: Mapping[str, Any] | None, out_dir: Path) -> Any:
    from se363_experiment_b.runner import b0_config, derived_config

    if eid == "B00":
        return b0_config(root)
    assert cfg is not None
    overrides = {k: dict(v) for k, v in cfg.get("baseline_overrides", {}).items()}
    overrides["runtime"] = {**overrides.get("runtime", {}), "seed": int(cfg["inference"]["seed"])}
    return derived_config(root, out_dir, overrides, f"{eid}-test")


# ---------------------------------------------------------------------------------------------- freeze

TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt")


def pinned_settings(
    root: Path, eid: str, config: Any, run_cfg: Mapping[str, Any] | None, art: Path | None
) -> dict[str, Any]:
    """Human-readable copy of what the inference fingerprint hashes (model and tokenizer revision, file digests,
    runtime, vLLM, decoding, chunking) plus what it does not cover: the LoRA adapter and its training settings
    (B06) and the retrieval configuration (B03). Recorded in the frozen manifest; never read back to run."""
    from dataclasses import asdict

    from se363_experiment_b import demos as demos_mod

    files = dict(sorted(config.model.files.items()))
    out: dict[str, Any] = {
        "model": {"repo": config.model.repo, "revision": config.model.revision, "files_sha256": files},
        "tokenizer": {
            "source": f"{config.model.repo}@{config.model.revision} (the model snapshot)",
            "files_sha256": {k: v for k, v in files.items() if k in TOKENIZER_FILES},
        },
        "runtime": asdict(config.runtime),
        "vllm": asdict(config.vllm) if config.vllm is not None else None,
        "generation": asdict(config.generation),
        "chunking": asdict(config.chunking),
    }
    if eid == "B06":
        assert art is not None and run_cfg is not None
        record = _json(art / "artifact_manifest.json")
        out["adapter"] = {
            "artifact": _rel(root, art),
            "adapter_model.safetensors": sha256_file(art / "adapter/adapter_model.safetensors"),
            "adapter_config.json": sha256_file(art / "adapter/adapter_config.json"),
            "base": record["base"],
            "lora": record["lora"],
            "best_epoch": record.get("best_epoch"),
            "epochs_run": record.get("epochs_run"),
            "quantization_in_training": run_cfg["model"].get("quantization"),
            "training": run_cfg.get("training"),
            "inference": "vLLM BF16 base + LoRA adapter (vllm_lora)",
        }
    if eid == "B03":
        out["retrieval"] = {
            "encoder": f"{demos_mod.E5_REPO}@{demos_mod.E5_REVISION}",
            "k_retrieved": 2,
            "shared_zero_event_demo": "first fixed B02 demo (same for every article, as on Dev)",
            "pool": "all Train articles without review flags (record_manifest of v0.4-cumulative-1150)",
            "exclusions": "same leakage group as the target; demos longer than the token cap",
            "max_demo_tokens": demos_mod.MAX_DEMO_TOKENS,
            "max_total_tokens": demos_mod.MAX_TOTAL_TOKENS,
            "similarity": "cosine of e5 embeddings, ties by article id",
            "test_labels_used": False,
        }
    return out


def freeze(
    root: Path, official: Mapping[str, Mapping[str, Any]], selection_report: Path, out_dir: Path | None = None
) -> Path:
    """``official``: ID -> {"run_dir": ..., "variant": "inner"|"refit" (SFT), "artifact_dir": ... (SFT)}."""
    import tempfile

    from se363_experiment_a.artifacts import check_sums
    from se363_experiment_a.runs import source_tree_sha256

    from se363_experiment_b.runner import b0_config

    out_dir = out_dir or final_dir(root)
    target = out_dir / FROZEN_NAME
    if target.exists():
        raise FileExistsError(f"already frozen (never rewritten): {target}")
    selection = _json(selection_report)
    for key in ("selected", "test_systems", "decided_on", "test_seen"):
        if key not in selection:
            raise FrozenManifestError(f"model selection report lacks {key!r}")
    if selection["test_seen"] is not False or selection["decided_on"] != "dev":
        raise FrozenManifestError("model selection must be decided on Dev without Test")
    systems = list(selection["test_systems"])
    if "B00" not in systems or len(systems) > MAX_TEST_SYSTEMS or len(set(systems)) != len(systems):
        raise FrozenManifestError(f"Test systems must be B00 + at most 2 selected systems, got {systems}")
    if selection["selected"] not in systems or any(e not in ("B00", *PROMPTING, *SFT) for e in systems):
        raise FrozenManifestError("the selected system must be one of the Test systems, all within B00-B07")
    if sum(e in SFT for e in systems) > 1 or sum(e in PROMPTING for e in systems) > 1:
        raise FrozenManifestError("at most one prompting and one SFT system besides B00")
    pair = None
    if any(e in SFT for e in systems):
        pair_path = outputs_root(root) / "_dev_official/pair_decision.json"
        if not pair_path.exists():
            raise FrozenManifestError("an SFT system needs the official B05/B06 pair decision")
        pair = _json(pair_path)
    ev = b0_config(root).evaluation
    entries: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for eid in systems:
            spec = official.get(eid)
            if spec is None:
                raise FrozenManifestError(f"no official run for {eid}")
            entry: dict[str, Any] = {}
            cfg = None
            if eid == "B00":
                record = root / spec["run_dir"] / "import_record.json"
                if verify_checksums(record.parent):
                    raise FrozenManifestError("B00 import record changed")
                entry["run"] = {
                    "run_dir": spec["run_dir"],
                    "import_record_sha256": sha256_file(record),
                    "dev_typed_event_micro_f1": _json(record)["dev"]["typed_event_micro_f1"],
                }
            else:
                run_dir = root / spec["run_dir"]
                manifest = _json(run_dir / "run_manifest.json")
                if (
                    manifest["experiment_id"] != eid
                    or manifest["status"] != "completed"
                    or manifest["profile"] != "full"
                ):
                    raise FrozenManifestError(f"{eid}: {run_dir.name} is not a completed full {eid} run")
                bad = verify_checksums(run_dir)
                if bad:
                    raise FrozenManifestError(f"{eid}: run files changed: {bad[:5]}")
                cfg = _json(run_dir / "config.json")
                entry["run"] = {
                    "run_dir": _rel(root, run_dir),
                    "run_id": manifest["run_id"],
                    "seed": manifest.get("seed"),
                    "config_resolved_sha256": manifest["config"]["_meta"]["resolved_sha256"],
                    "run_sha256sums": sha256_file(run_dir / "SHA256SUMS"),
                }
            entry["method"] = method_spec(eid, cfg or {})
            config = None
            if eid != "B05":
                config = baseline_config_for(root, eid, cfg, Path(tmp) / eid)
                entry["generation"] = {
                    "inference_fingerprint": config.inference_fingerprint(),
                    "seed": config.runtime.seed,
                    "n_ctx": config.runtime.n_ctx,
                }
            if eid in SFT:
                assert pair is not None
                variant = spec["variant"]
                if variant != pair["official_variant"]:
                    raise FrozenManifestError(f"{eid}: variant {variant} is not the official pair variant")
                art = root / spec["artifact_dir"]
                sums = check_sums(art)
                if not sums["passed"]:
                    raise FrozenManifestError(f"{eid}: artifact checksums fail: {sums}")
                record = _json(art / "artifact_manifest.json")
                if record["run_id"] != entry["run"]["run_id"] or record["variant"] != variant:
                    raise FrozenManifestError(f"{eid}: artifact is from another run or variant")
                passed = [
                    r.name for r in sorted((art / "verification").glob("reload_*.json")) if _json(r).get("passed")
                ]
                if not passed:
                    raise FrozenManifestError(f"{eid}: no passed reload verification in {art}/verification")
                entry["artifact"] = {
                    "artifact_dir": _rel(root, art),
                    "variant": variant,
                    "sha256sums": sha256_file(art / "SHA256SUMS"),
                    "verifications_passed": passed,
                }
            if config is not None:
                entry["pinned"] = pinned_settings(
                    root, eid, config, cfg, root / spec["artifact_dir"] if eid in SFT else None
                )
            entries[eid] = entry
    from dataclasses import asdict

    paths = RepoPaths(root)
    frozen = {
        "kind": "se363-experiment-b-frozen-evaluation-manifest",
        "frozen_at": utc_now(),
        "rule": "written once after the Dev-based selection; Test is evaluated only with these systems",
        "model_selection": {
            "report": _rel(root, Path(selection_report)),
            "report_sha256": sha256_file(Path(selection_report)),
            "selected": selection["selected"],
            "test_systems": systems,
        },
        "sft_pair": pair,
        "evaluation": {"version": ev.version, "settings": asdict(ev)},
        "dataset": {
            "articles": _rel(root, paths.articles),
            "annotations": _rel(root, paths.annotations),
            "split": _rel(root, paths.splits_dir),
            "digests": "see test_split (checked against split_manifest.json)",
        },
        "selection_rule": selection.get("rule"),
        "test_split": split_digests(root),
        "test_articles": len(test_ids(root)),
        "systems": entries,
        "code": {"git": git_state(root), "source_tree_sha256": source_tree_sha256(root, SOURCE_DIRS)},
        "reference_label_status": "LLM-generated reference annotations (prelabels), not human-verified gold",
    }
    _write(target, frozen)
    (out_dir / f"{FROZEN_NAME}.sha256").write_text(f"{sha256_file(target)}  {FROZEN_NAME}\n")
    return target


def load_frozen(root: Path, path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else final_dir(root) / FROZEN_NAME
    if not path.exists():
        raise FrozenManifestError(f"Test is locked: no frozen evaluation manifest at {path}")
    recorded = (path.parent / f"{path.name}.sha256").read_text().split()[0]
    actual = sha256_file(path)
    if actual != recorded:
        raise FrozenManifestError("the frozen evaluation manifest changed after freezing")
    frozen = _json(path)
    frozen["_sha256"] = actual
    frozen["_dir"] = str(path.parent)
    return frozen


# ---------------------------------------------------------------------------------------------- Test assets


def prepare_test_assets(
    root: Path, frozen: Mapping[str, Any], embed: Callable[[Dataset, list[str]], Any] | None = None
) -> dict[str, Any]:
    """Local, after freezing: B03 retrieval targets = Test ids, pool = all non-flagged Train articles (same rule
    as Dev); B04 candidates = A06 COMPANY mentions of the frozen Experiment A Test run. Only for the frozen
    systems that need them. ``embed`` (tests) replaces the e5 encoder."""
    from se363_experiment_a.data import load_repo

    from se363_experiment_b import data as data_mod
    from se363_experiment_b import demos as demos_mod

    out = test_assets_dir(root)
    variants = {e["method"]["variant"] for e in frozen["systems"].values()}
    record: dict[str, Any] = {"frozen_manifest_sha256": frozen["_sha256"], "files": {}}
    if "fewshot_retrieval" in variants:
        train = load_repo(root)
        refs = load_test_references_text_only(root, frozen)
        merged = Dataset(
            "repo+test-text",
            train.train_ids,
            [],
            {**train.articles, **refs.articles},
            dict(train.references),
            {**train.groups, **refs.groups},
            {},
            ".",
        )
        ids_test = list(refs.ids)
        pool = [
            a
            for a in train.ids("train")
            if a
            not in demos_mod.flagged_ids(root / "data/phase3/annotations/v0.4-cumulative-1150/record_manifest.jsonl")
        ]
        demos = data_mod.read_asset(data_mod.DEMOS, root)
        from se363_experiment_b.preflight import qwen_tokenizer

        tok = qwen_tokenizer(root)
        lengths = {
            a: demos_mod.demo_tokens(merged, a, lambda t: len(tok(t, add_special_tokens=False)["input_ids"]))
            for a in pool
        }
        if embed is None:
            from se363_experiment_b.preflight import hf_snapshot

            e5 = hf_snapshot(demos_mod.E5_REPO, demos_mod.E5_REVISION)
            embed = lambda ds, ids: demos_mod.e5_embeddings(ds, ids, e5, e5)  # noqa: E731
        ids_all = pool + ids_test
        emb = dict(zip(ids_all, embed(merged, ids_all), strict=True))
        table = demos_mod.retrieve(merged, ids_test, pool, emb, lengths, demos["b02_fixed"]["demos"][0])
        _write(out / "b03_retrieval_test.json", {"targets": table, "pool": len(pool)})
        record["files"]["b03_retrieval_test.json"] = sha256_file(out / "b03_retrieval_test.json")
    if "ner_assisted" in variants:
        a06 = root / "experiments/outputs/experiment_a/_final/test/A06/predictions/test_predictions.jsonl"
        rows = {str(r["article_id"]): r for r in iter_jsonl(a06)}
        ids = test_ids(root)
        if set(rows) != set(ids):
            raise FrozenManifestError("A06 Test predictions do not cover the Test ids")
        cands = {
            a: sorted(
                {(e["field"], e["start"], e["end"], e["text"]) for e in rows[a]["entities"] if e["label"] == "COMPANY"}
            )
            for a in ids
        }
        _write(
            out / "ner_candidates_test.json",
            {
                "source": _rel(root, a06),
                "source_sha256": sha256_file(a06),
                "articles": {
                    a: [{"field": f, "start": s, "end": e, "text": t} for f, s, e, t in v] for a, v in cands.items()
                },
            },
        )
        record["files"]["ner_candidates_test.json"] = sha256_file(out / "ner_candidates_test.json")
    _write(out / "test_assets_manifest.json", record)
    return record


def load_test_references_text_only(root: Path, frozen: Mapping[str, Any]) -> Any:
    """Test text + groups (retrieval needs the leakage groups); the reference labels are dropped."""
    arts = load_test_articles(root, frozen)
    groups = {
        str(r["article_id"]): str(r["group_id"])
        for r in iter_jsonl(RepoPaths(root).splits_dir / "article_group_mapping.jsonl")
        if str(r["article_id"]) in set(arts.ids)
    }
    arts.groups = groups  # type: ignore[attr-defined]
    return arts


def _test_asset(root: Path, frozen: Mapping[str, Any], name: str) -> dict[str, Any]:
    d = test_assets_dir(root)
    rec = _json(d / "test_assets_manifest.json")
    if rec["frozen_manifest_sha256"] != frozen["_sha256"] or sha256_file(d / name) != rec["files"][name]:
        raise FrozenManifestError(f"Test asset {name} does not belong to this frozen manifest")
    return _json(d / name)


# ---------------------------------------------------------------------------------------------- predict


def _out(frozen: Mapping[str, Any], eid: str) -> Path:
    return Path(frozen["_dir"]) / "test" / eid


def test_method_inputs(root: Path, frozen: Mapping[str, Any], eid: str, arts: Any) -> Any:

    from se363_experiment_b import data as data_mod
    from se363_experiment_b.runner import MethodInputs
    from se363_experiment_b.targets import article_target

    entry = frozen["systems"][eid]
    spec = method_spec(eid, _json(root / entry["run"]["run_dir"] / "config.json") if eid not in ("B00",) else {})
    if spec != entry["method"]:
        raise FrozenManifestError(f"{eid}: prompts differ from the frozen ones")
    system = (
        (root / "experiments/initial_baseline/prompts/b0_events_v1.md").read_text("utf-8")
        if eid == "B00"
        else prompting.B01_PROMPT.read_text("utf-8")
    )
    v = spec["variant"]
    if v in ("zero_shot", "sft"):
        return MethodInputs(v, system)
    if v in ("fewshot_fixed", "fewshot_retrieval"):
        # Train demos, never the Test labels: on the instance the Train/Dev GPU bundle of the Dev runs (its digests
        # are checked against the split manifest), locally the repository dataset under ``root``.
        if os.environ.get("SE363_DATA_BUNDLE"):
            train = load_dataset("bundle")
        else:
            train = load_repo(root)
        if v == "fewshot_fixed":
            chosen = {a: data_mod.read_asset(data_mod.DEMOS, root)["b02_fixed"]["demos"] for a in arts.ids}
        else:
            table = _test_asset(root, frozen, "b03_retrieval_test.json")["targets"]
            chosen = {a: table[a]["demos"] for a in arts.ids}
        turns = {
            a: [prompting.demo_turn(train.articles[d], article_target(train.references[d])) for d in chosen[a]]
            for a in arts.ids
        }
        return MethodInputs(v, system, demos=turns)
    if v == "ner_assisted":
        cands = _test_asset(root, frozen, "ner_candidates_test.json")["articles"]
        return MethodInputs(v, system, candidates=cands, hint=prompting.B04_HINT.read_text("utf-8"))
    return MethodInputs(
        v,
        prompting.B07_PASS1.read_text("utf-8"),
        pass2_system=prompting.B07_PASS2.read_text("utf-8"),
        pass2_template=prompting.B07_CANDIDATES.read_text("utf-8"),
    )


def predict(
    root: Path,
    eid: str,
    frozen_path: Path | None = None,
    backend: Any = None,
    sft_generator: Callable[[Any, Sequence[str]], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Test predictions of one frozen system; no reference labels are loaded.

    Qwen systems (B00-B04, B06, B07) run through ``run_method`` with the frozen baseline config (fingerprint
    checked) and the backend (vLLM on the GPU, the LoRA adapter for B06; tests pass a scripted backend). B05
    generates with the frozen ViT5 artifact (``sft_generator`` replaces it in tests)."""
    from se363_experiment_a.artifacts import check_sums

    from se363_experiment_b.runner import b0_plans, run_method

    frozen = load_frozen(root, frozen_path)
    if eid not in frozen["systems"]:
        raise FrozenManifestError(f"{eid} is not a frozen Test system")
    entry = frozen["systems"][eid]
    if entry.get("artifact"):
        art = root / entry["artifact"]["artifact_dir"]
        if sha256_file(art / "SHA256SUMS") != entry["artifact"]["sha256sums"] or not check_sums(art)["passed"]:
            raise FrozenManifestError(f"{eid}: model artifact differs from the frozen one")
    out = _out(frozen, eid)
    pred_path = out / "predictions/test_predictions.jsonl"
    if pred_path.exists():
        raise FileExistsError(f"Test predictions exist (never overwritten): {pred_path}")
    arts = load_test_articles(root, frozen)
    articles = [arts.articles[a] for a in arts.ids]
    info: dict[str, Any] = {
        "experiment_id": eid,
        "frozen_manifest_sha256": frozen["_sha256"],
        "started_at": utc_now(),
        "articles": len(arts.ids),
        "data_source": arts.source,
        "reference_labels_loaded": False,
    }
    t0 = time.time()
    if eid == "B05":
        if sft_generator is None:
            sft_generator = vit5_test_generator(root, frozen)
        preds = sft_generator(arts, arts.ids)
    else:
        run_cfg = None if eid == "B00" else _json(root / entry["run"]["run_dir"] / "config.json")
        config = baseline_config_for(root, eid, run_cfg, out / "inputs")
        if config.inference_fingerprint() != entry["generation"]["inference_fingerprint"]:
            raise FrozenManifestError(f"{eid}: baseline inference fingerprint differs from the frozen one")
        if backend is None:
            from se363_experiment_b.backends import BVllmBackend

            lora = (root / entry["artifact"]["artifact_dir"] / "adapter") if eid == "B06" else None
            backend = BVllmBackend(config, lora_dir=lora)
        inputs = test_method_inputs(root, frozen, eid, arts)
        plans = b0_plans(root, articles, backend.count_tokens)
        res = run_method(
            backend, config, inputs, articles, plans, out / "predictions/test_raw_outputs.jsonl", f"{eid}-test"
        )
        preds = res["predictions"]
        info["timing"] = res["timing"]
        info["requests"] = len(res["rows"])
    info["seconds"] = round(time.time() - t0, 1)
    if [p["article_id"] for p in preds] != list(arts.ids):
        raise FrozenManifestError("Test predictions do not cover the Test ids in order")
    pred_path.parent.mkdir(parents=True, exist_ok=True)
    pred_path.write_text("".join(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n" for p in preds), "utf-8")
    info["predictions_sha256"] = sha256_file(pred_path)
    info["ended_at"] = utc_now()
    _write(out / "metrics/test_prediction_run.json", info)
    return info


def vit5_test_generator(root: Path, frozen: Mapping[str, Any]) -> Callable[[Any, Sequence[str]], list[dict[str, Any]]]:
    """Greedy generation with the frozen ViT5 artifact, the input window of its run, and B0 post-processing."""
    import torch
    from transformers import T5ForConditionalGeneration

    from se363_experiment_b import vit5_tokenizer
    from se363_experiment_b.pipeline import vit5_generate
    from se363_experiment_b.recipes.vit5_sft import Vit5Recipe

    entry = frozen["systems"]["B05"]
    art = root / entry["artifact"]["artifact_dir"]
    run_dir = root / entry["run"]["run_dir"]
    summary = _json(run_dir / "metrics/summary.json")
    cfg = _json(run_dir / "config.json")
    window, overlap = summary["input"]["window"], summary["input"]["overlap"]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def gen(arts: Any, ids: Sequence[str]) -> list[dict[str, Any]]:
        tok = vit5_tokenizer.load_saved(art)
        model = T5ForConditionalGeneration.from_pretrained(str(art / "model")).to(device)
        recipe = Vit5Recipe(model, [], [], device, int(summary["input"]["batch_tokens"]))
        ds = Dataset("test-text", [], [], arts.articles, {}, {}, {}, ".")
        _, preds = vit5_generate(ds, ids, recipe, tok, window, overlap, cfg["generation"])
        return preds

    return gen


# ---------------------------------------------------------------------------------------------- score


def score(root: Path, eid: str, frozen_path: Path | None = None) -> dict[str, Any]:
    from se363_experiment_b.evaluate import headline
    from se363_experiment_b.evaluate import score as score_b
    from se363_experiment_b.runner import b0_config

    frozen = load_frozen(root, frozen_path)
    out = _out(frozen, eid)
    target = out / "metrics/test_metrics.json"
    if target.exists():
        raise FileExistsError(f"Test already scored (never overwritten): {target}")
    run_info = _json(out / "metrics/test_prediction_run.json")
    pred_path = out / "predictions/test_predictions.jsonl"
    if (
        run_info["frozen_manifest_sha256"] != frozen["_sha256"]
        or sha256_file(pred_path) != run_info["predictions_sha256"]
    ):
        raise FrozenManifestError(f"{eid}: Test predictions do not belong to this frozen manifest")
    ev = b0_config(root).evaluation
    if ev.version != frozen["evaluation"]["version"]:
        raise FrozenManifestError("evaluator version changed since freezing")
    ds = load_test_references(root, frozen)
    ids = test_ids(root)
    metrics, rows, errors = score_b(list(iter_jsonl(pred_path)), ds, ids, ev)
    _write(
        target,
        {
            "evaluation_version": ev.version,
            "split": "test",
            "experiment_id": eid,
            "frozen_manifest_sha256": frozen["_sha256"],
            "scored_at": utc_now(),
            **metrics,
        },
    )
    (out / "metrics/test_article_metrics.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) + "\n" for r in rows), "utf-8"
    )
    (out / "predictions/test_error_records.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) + "\n" for r in errors), "utf-8"
    )
    return {"experiment_id": eid, **headline(metrics)}
