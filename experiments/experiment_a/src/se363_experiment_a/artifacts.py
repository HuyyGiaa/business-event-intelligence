"""Reusable model artifacts of the trained Experiment A models, and their reload verification.

``experiments/model_artifacts/experiment_a/<ID>_<name>/<run_id>/`` (never versioned in git; ``SE363_ARTIFACTS``
overrides the root on a GPU instance):

```
model.safetensors            best checkpoint weights (A08: adapter_model.safetensors, LoRA only)
config.json                  resolved run configuration (architecture, adapter, inference, seed)
run_manifest.json            the run's manifest (data digests, environment, checkpoint digests)
label_map.json  inference.json  artifact_manifest.json  README.md  SHA256SUMS
vocabulary.json              A01: Train vocabulary
tokenizer/ backbone_config/  A02-A04: tokenizer and encoder configuration at the pinned revision
gliner_config.json tokenizer/  A06
adapter_config.json merge.json baseline_config.toml tokenizer files   A08
metrics/                     Dev metrics, training summary and history of the run
verification/                reload reports (outside SHA256SUMS: written after export)
```

Reload rebuilds the model exactly as the notebook built it and loads the weights strictly; verification
predicts Dev the way the final Dev evaluation did (one article at a time) and compares with the run's
predictions. A08 is verified by re-merging the adapter into the pinned base and comparing the merged weight
digests with those the run recorded (identical weights give the same vLLM generation)."""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_nlp_core.contracts import ENTITY_LABELS
from se363_nlp_core.io import sha256_file

TRAINED = {"A01", "A02", "A03", "A04", "A06", "A08"}
TAGGERS = {"A02", "A03", "A04"}
SUMS = "SHA256SUMS"
UNSUMMED = ("verification",)
RUN_METRICS = (
    "dev_metrics.json",
    "summary.json",
    "training_summary.json",
    "training_history.jsonl",
    "model_info.json",
    "dev_latency_summary.json",
    "merge.json",
    "gpu_release_before_vllm.json",
)


class ArtifactError(RuntimeError):
    pass


def artifacts_root(root: Path) -> Path:
    return Path(os.environ.get("SE363_ARTIFACTS", root / "experiments/model_artifacts")) / "experiment_a"


def artifact_dir_for(root: Path, manifest: Mapping[str, Any]) -> Path:
    return artifacts_root(root) / f"{manifest['experiment_id']}_{manifest['experiment_name']}" / manifest["run_id"]


# ---------------------------------------------------------------------------------------------- checksums
def write_sums(directory: Path) -> Path:
    lines = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        rel = path.relative_to(directory)
        if rel.name == SUMS or rel.parts[0] in UNSUMMED:
            continue
        lines.append(f"{sha256_file(path)}  {rel.as_posix()}")
    target = directory / SUMS
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def check_sums(directory: Path) -> dict[str, Any]:
    """Every listed file present with its digest, and no unlisted file (outside ``verification/``)."""
    directory = Path(directory)
    listed: dict[str, str] = {}
    for line in (directory / SUMS).read_text(encoding="utf-8").splitlines():
        digest, rel = line.split("  ", 1)
        listed[rel] = digest
    bad = sorted(r for r, d in listed.items() if not (directory / r).is_file() or sha256_file(directory / r) != d)
    present = {
        p.relative_to(directory).as_posix()
        for p in directory.rglob("*")
        if p.is_file() and p.name != SUMS and p.relative_to(directory).parts[0] not in UNSUMMED
    }
    extra = sorted(present - set(listed))
    return {"files": len(listed), "mismatched": bad, "unlisted": extra, "passed": not bad and not extra}


# ---------------------------------------------------------------------------------------------- export
def _save_weights(state: Mapping[str, Any], path: Path, metadata: Mapping[str, str]) -> dict[str, Any]:
    from safetensors.torch import save_file

    tensors = {k: v.detach().cpu().contiguous().clone() for k, v in state.items()}
    save_file(tensors, str(path), metadata=dict(metadata))
    return {
        "file": path.name,
        "tensors": len(tensors),
        "parameters": int(sum(t.numel() for t in tensors.values())),
        "dtypes": sorted({str(t.dtype) for t in tensors.values()}),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _tokenizer_files(cfg: Mapping[str, Any], out: Path) -> dict[str, Any]:
    """Tokenizer and encoder configuration at the pinned revision (A02-A04), as used by the notebook."""
    from transformers import AutoConfig, AutoTokenizer

    m = cfg["model"]
    tok = AutoTokenizer.from_pretrained(m["repo"], revision=m["revision"])
    tok.save_pretrained(out / "tokenizer")
    conf = AutoConfig.from_pretrained(m["repo"], revision=m["revision"])
    for key, value in (m.get("smoke_overrides") or {}).items():  # smoke runs: random-init encoder of this shape
        setattr(conf, key, value)
    conf.save_pretrained(out / "backbone_config")
    return {"tokenizer": type(tok).__name__, "backbone": conf.model_type, "layers": conf.num_hidden_layers}


def _gliner_files(cfg: Mapping[str, Any], out: Path) -> dict[str, Any]:
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    from se363_experiment_a.recipes.gliner_ner import verify_snapshot

    m = cfg["model"]
    local = Path(snapshot_download(m["repo"], revision=m["revision"], allow_patterns=["gliner_config.json"]))
    shutil.copy2(local / "gliner_config.json", out / "gliner_config.json")
    encoder = json.loads((local / "gliner_config.json").read_text())["model_name"]
    AutoTokenizer.from_pretrained(encoder).save_pretrained(out / "tokenizer")
    try:
        pins = verify_snapshot(local, m["revision"]) if (local / "model.safetensors").exists() else None
    except Exception as exc:  # recorded, never silent
        pins = {"error": f"{type(exc).__name__}: {exc}"}
    return {"encoder": encoder, "base_snapshot_sha256": pins}


def _a08_files(root: Path, run_dir: Path, cfg: Mapping[str, Any], out: Path) -> dict[str, Any]:
    from se363_experiment_a.recipes.qwen_lora import TARGET_MODULES

    lora = dict(cfg["lora"])
    adapter_cfg = {
        "peft_type": "LORA",
        "task_type": "CAUSAL_LM",
        "r": int(lora["r"]),
        "lora_alpha": int(lora["alpha"]),
        "lora_dropout": float(lora.get("dropout", 0.0)),
        "target_modules": TARGET_MODULES,
        "bias": "none",
        "base_model_name_or_path": cfg["model"]["repo"],
        "revision": cfg["model"]["revision"],
        "training_quantization": cfg["model"].get("quantization"),
    }
    (out / "adapter_config.json").write_text(json.dumps(adapter_cfg, indent=2, sort_keys=True) + "\n")
    for rel, name in (("metrics/merge.json", "merge.json"), ("inputs/baseline_config.toml", "baseline_config.toml")):
        if (run_dir / rel).exists():
            shutil.copy2(run_dir / rel, out / name)
    base = root / cfg["model"]["path"]
    copied = []
    for name in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "generation_config.json"):
        if (base / name).exists():
            shutil.copy2(base / name, out / name)
            copied.append(name)
    return {"adapter_config": adapter_cfg, "tokenizer_files": copied}


def export(run_dir: Path, root: Path | None = None, out_dir: Path | None = None) -> Path:
    """Write the artifact of a finished training run. Refuses to overwrite an existing artifact."""
    import torch

    from se363_experiment_a.bio import TAG2ID, TAGS
    from se363_experiment_a.data import repo_root
    from se363_experiment_a.runs import utc_now

    root = root or repo_root()
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    eid = manifest["experiment_id"]
    if eid not in TRAINED:
        raise ArtifactError(f"{eid} has no trained weights to export (pretrained model, pinned revision)")
    if manifest["status"] not in {"completed", "smoke_completed"}:
        raise ArtifactError(f"run status is {manifest['status']!r}: only finished runs are exported")
    out = Path(out_dir) if out_dir else artifact_dir_for(root, manifest)
    if out.exists():
        raise FileExistsError(f"artifact exists (never overwritten): {out}")
    out.mkdir(parents=True)
    try:
        meta = {"experiment_id": eid, "run_id": manifest["run_id"], "seed": str(manifest.get("seed"))}
        details: dict[str, Any] = {}
        if eid == "A08":
            src = run_dir / "checkpoints/selected_adapter.pt"
            state = torch.load(src, map_location="cpu", weights_only=False)
            weights = _save_weights(state, out / "adapter_model.safetensors", meta)
            ckpt = {"epoch": None, "best": None}
            details = _a08_files(root, run_dir, cfg, out)
            labels: dict[str, Any] = {"entity_labels": list(ENTITY_LABELS), "output": "A0 JSON entities"}
        else:
            src = run_dir / "checkpoints/best.pt"
            ckpt = torch.load(src, map_location="cpu", weights_only=False)
            weights = _save_weights(ckpt["model"], out / "model.safetensors", meta)
            if eid == "A01":
                shutil.copy2(run_dir / "checkpoints/vocabulary.json", out / "vocabulary.json")
                details = {"vocabulary_size": len(json.loads((out / "vocabulary.json").read_text()))}
                labels = {"tags": list(TAGS), "tag2id": dict(TAG2ID), "scheme": "BIO, word level"}
            elif eid in TAGGERS:
                details = _tokenizer_files(cfg, out)
                labels = {"tags": list(TAGS), "tag2id": dict(TAG2ID), "scheme": "BIO, first subword of each word"}
            else:  # A06
                details = _gliner_files(cfg, out)
                labels = {"prompts": cfg["labels"]["prompts"], "threshold": cfg["inference"]["threshold"]}
        (out / "label_map.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
        inference = {
            "adapter": cfg.get("adapter"),
            "inference": cfg.get("inference"),
            "prediction": "per article: recipe.predict([article_id], docs_of_that_article) (as the final Dev "
            "evaluation); batching inside an article by length with inference.eval_batch_size",
            "segmenter_cache": "VnCoreNLP segmentation from the run's cache (Train/Dev) or a Test cache",
        }
        (out / "inference.json").write_text(json.dumps(inference, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
        shutil.copy2(run_dir / "config.json", out / "config.json")
        shutil.copy2(run_dir / "run_manifest.json", out / "run_manifest.json")
        (out / "metrics").mkdir()
        for name in RUN_METRICS:
            if (run_dir / "metrics" / name).exists():
                shutil.copy2(run_dir / "metrics" / name, out / "metrics" / name)
        summary = (
            json.loads((run_dir / "metrics/summary.json").read_text())
            if (run_dir / "metrics/summary.json").exists()
            else {}
        )
        training = summary.get("training") or {}
        source_digest = manifest.get("checkpoints", {}).get(f"checkpoints/{src.name}", {}).get("sha256")
        actual_digest = sha256_file(src)
        record = {
            "kind": "se363-experiment-a-model-artifact",
            "experiment_id": eid,
            "experiment_name": manifest["experiment_name"],
            "run_id": manifest["run_id"],
            "run_kind": manifest["kind"],
            "comparable": manifest["comparable"],
            "seed": manifest.get("seed"),
            "seed_override": cfg.get("_meta", {}).get("seed_override"),
            "base_model": {k: cfg["model"].get(k) for k in ("repo", "revision", "pretrained", "head", "license")},
            "best_epoch": training.get("best_epoch", ckpt.get("epoch")),
            "selection": training.get("selection_metric") or cfg.get("training", {}).get("selection_metric"),
            "best_value": ckpt.get("best"),
            "dev": summary.get("dev"),
            "evaluation_version": summary.get("evaluation_version"),
            "weights": weights,
            "source_checkpoint": {
                "path": f"checkpoints/{src.name}",
                "sha256": actual_digest,
                "manifest_sha256": source_digest,
                "matches_manifest": source_digest in (None, actual_digest),
            },
            "details": details,
            "source_tree_sha256": manifest.get("source_tree_sha256"),
            "config_resolved_sha256": cfg.get("_meta", {}).get("resolved_sha256"),
            "exported_at": utc_now(),
            "not_included": "optimizer state and last.pt (training resumption only); Train/Dev/Test text",
        }
        if source_digest not in (None, actual_digest):
            raise ArtifactError(f"checkpoint {src.name} differs from the digest in the run manifest")
        (out / "artifact_manifest.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True, default=str) + "\n"
        )
        (out / "README.md").write_text(readme(record), encoding="utf-8")
        write_sums(out)
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)  # never leave a half-written artifact behind
        raise
    return out


def readme(record: Mapping[str, Any]) -> str:
    eid = record["experiment_id"]
    base = record["base_model"]
    dev = record.get("dev") or {}
    how = {
        "A01": "BiLSTMRecipe.for_inference(config['model'], Vocabulary.load('vocabulary.json'), device, batch_size)",
        "A06": "load_gliner(repo, revision, device) (pinned GLiNER snapshot), then load_state_dict(model.safetensors)",
        "A08": "merge_adapter(<Qwen3-4B at revision>, adapter_model.safetensors, config['lora'], out_dir), then vLLM "
        "with baseline_config.toml",
    }.get(eid, "AutoModel.from_config(backbone_config) + TransformerTagger(head) + tokenizer/, then load_state_dict")
    return "\n".join(
        [
            f"# {eid} {record['experiment_name']}: model artifact",
            "",
            f"- Run `{record['run_id']}` ({record['run_kind']}), seed {record['seed']}, best epoch "
            f"{record.get('best_epoch')}.",
            f"- Base model: `{base.get('repo')}` @ `{base.get('revision')}`.",
            f"- Dev strict micro F1 (eval {record.get('evaluation_version')}): {dev.get('strict_micro_f1')}.",
            f"- Weights: `{record['weights']['file']}`, sha256 `{record['weights']['sha256']}`.",
            "",
            "## Reload",
            "",
            "```python",
            "from se363_experiment_a.artifacts import load_model",
            "recipe = load_model(ARTIFACT_DIR, device)  # strict load; then recipe.predict(ids, docs)",
            "```",
            "",
            f"Built the same way as in the notebook: {how}.",
            "Check integrity first: `se363-exp-a verify-artifact ARTIFACT_DIR` (SHA256SUMS + Dev reload check).",
            "",
            "Not in git (weights). Reference annotations are LLM-generated prelabels, not fully human-verified.",
            "",
        ]
    )


# ---------------------------------------------------------------------------------------------- reload
def load_model(artifact_dir: Path, device: Any) -> Any:
    """A prediction-ready recipe rebuilt from the artifact (strict weight loading). Not for A08."""
    import torch
    from safetensors.torch import load_file

    from se363_experiment_a.bio import TAGS

    artifact_dir = Path(artifact_dir)
    cfg = json.loads((artifact_dir / "config.json").read_text(encoding="utf-8"))
    eid = cfg["experiment"]["id"]
    m = cfg["model"]
    state = load_file(str(artifact_dir / "model.safetensors"), device="cpu")
    if eid == "A01":
        from se363_experiment_a.recipes.taggers import BiLSTMRecipe
        from se363_experiment_a.vocab import Vocabulary

        recipe = BiLSTMRecipe.for_inference(
            m, Vocabulary.load(artifact_dir / "vocabulary.json"), device, int(cfg["training"]["batch_size"])
        )
        recipe.model.load_state_dict(state, strict=True)
    elif eid in TAGGERS:
        from transformers import AutoConfig, AutoModel, AutoTokenizer

        from se363_experiment_a.adapters.subwords import SubwordEncoder
        from se363_experiment_a.models.transformer_tagger import TransformerTagger
        from se363_experiment_a.recipes.taggers import TaggerRecipe

        tok = AutoTokenizer.from_pretrained(artifact_dir / "tokenizer")
        backbone = AutoModel.from_config(
            AutoConfig.from_pretrained(artifact_dir / "backbone_config"), add_pooling_layer=False
        )
        model = TransformerTagger(backbone, len(TAGS), m["head"], m["dropout"])
        model.load_state_dict(state, strict=True)
        a = cfg["adapter"]
        encoder = SubwordEncoder(tok, a["max_length"], a["overlap_words"])
        recipe = TaggerRecipe(
            model,
            encoder,
            [],
            [],
            [],
            device,
            int(cfg["training"]["batch_size"]),
            int(cfg["inference"]["eval_batch_size"]),
        )
    elif eid in {"A05", "A06"}:
        raise ArtifactError("use load_gliner_model for GLiNER (needs the dataset object)")
    else:
        raise ArtifactError(f"{eid}: no reloadable predictor here (A08 is merged and served by vLLM)")
    recipe.model.to(device)
    recipe.model.eval()
    torch.set_grad_enabled(False)
    return recipe


def load_gliner_model(artifact_dir: Path | None, cfg: Mapping[str, Any], dataset: Any, device: Any) -> Any:
    """GLiNER recipe for prediction: the pinned snapshot (A05) or with the artifact's weights (A06)."""
    import torch
    from safetensors.torch import load_file

    from se363_experiment_a.recipes.gliner_ner import GlinerRecipe, load_gliner

    m, inf = cfg["model"], cfg["inference"]
    model = load_gliner(m["repo"], m["revision"], device)
    if artifact_dir is not None:
        model.load_state_dict(load_file(str(Path(artifact_dir) / "model.safetensors"), device="cpu"), strict=True)
        model.to(device)
    model.eval()
    torch.set_grad_enabled(False)
    return GlinerRecipe(
        model,
        dataset,
        [],
        [],
        [],
        cfg["labels"]["prompts"],
        inf["threshold"],
        device,
        int(cfg.get("training", {}).get("batch_size", 1)),
        int(inf["eval_batch_size"]),
        int(cfg["adapter"]["overlap_words"]),
    )


def predict_articles(
    recipe: Any,
    cfg: Mapping[str, Any],
    dataset: Any,
    ids: Sequence[str],
    root: Path,
    device: Any,
    cache_path: Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Predict ``ids`` one article at a time, as the final Dev evaluation did (no reference labels used)."""
    from se363_experiment_a.adapters.word_tagging import build_docs
    from se363_experiment_a.pipeline import segmenter_for, timed_predictions

    docs, _ = build_docs(dataset, ids, segmenter_for(cfg, root, cache_path), with_tags=False)
    by_article: dict[str, list[Any]] = {}
    for d in docs:
        by_article.setdefault(d.article_id, []).append(d)
    return timed_predictions(lambda a: recipe.predict([a], by_article[a]), ids, device)


# ---------------------------------------------------------------------------------------------- verify
def _entity_keys(pred: Mapping[str, Any]) -> set[tuple[Any, ...]]:
    return {(e["field"], e["start"], e["end"], e["label"]) for e in pred.get("entities", [])}


def compare_predictions(
    reloaded: Mapping[str, Mapping[str, Any]], recorded: Mapping[str, Mapping[str, Any]], ids: Sequence[str]
) -> dict[str, Any]:
    differing, only_new, only_old = [], 0, 0
    for a in ids:
        new, old = _entity_keys(reloaded.get(a, {})), _entity_keys(recorded.get(a, {}))
        if new != old:
            differing.append(a)
            only_new += len(new - old)
            only_old += len(old - new)
    return {
        "articles": len(ids),
        "articles_differing": len(differing),
        "entities_only_reloaded": only_new,
        "entities_only_recorded": only_old,
        "exact_match": not differing,
        "differing_article_ids": differing,
    }


def verify_adapter(artifact_dir: Path, root: Path, scratch: Path) -> dict[str, Any]:
    """A08: merge the adapter into the pinned BF16 base on CPU; merged digests must equal the recorded ones."""
    from safetensors.torch import load_file

    from se363_experiment_a.recipes.qwen_lora import merge_adapter

    artifact_dir = Path(artifact_dir)
    cfg = json.loads((artifact_dir / "config.json").read_text(encoding="utf-8"))
    recorded = json.loads((artifact_dir / "merge.json").read_text(encoding="utf-8"))["files"]
    adapter = load_file(str(artifact_dir / "adapter_model.safetensors"), device="cpu")
    out = Path(scratch)
    t = time.time()
    got = merge_adapter(root / cfg["model"]["path"], adapter, cfg["lora"], out, None, cfg["training"]["seed"])
    files = {k: {"recorded": recorded.get(k), "remerged": v, "match": recorded.get(k) == v} for k, v in got.items()}
    return {
        "method": "re-merge adapter into pinned base (CPU, BF16), compare file sha256 with metrics/merge.json",
        "merged_dir": str(out),
        "seconds": round(time.time() - t, 1),
        "files": files,
        "exact_match": bool(files) and all(f["match"] for f in files.values()) and set(got) == set(recorded),
    }


def verify(
    artifact_dir: Path,
    device_name: str = "cpu",
    run_dir: Path | None = None,
    tolerance_f1: float = 0.0,
    a08_scratch: Path | None = None,
    keep_merged: bool = False,
) -> dict[str, Any]:
    """Checksums, strict reload and Dev predictions compared with the run's recorded Dev predictions.

    ``tolerance_f1`` 0 demands identical predictions (same device type as the run); on another device type
    (CPU after a GPU run) floating-point differences may flip a few tokens, so a small tolerance is allowed
    and every difference is reported."""
    import torch
    from se363_nlp_core.io import iter_jsonl

    from se363_experiment_a.data import load_dataset, repo_root
    from se363_experiment_a.evaluation import eval_config, evaluate, headline
    from se363_experiment_a.runs import outputs_root, utc_now

    root = repo_root()
    artifact_dir = Path(artifact_dir)
    report: dict[str, Any] = {"artifact": str(artifact_dir), "device": device_name, "started_at": utc_now()}
    sums = check_sums(artifact_dir)
    report["checksums"] = sums
    record = json.loads((artifact_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
    cfg = json.loads((artifact_dir / "config.json").read_text(encoding="utf-8"))
    eid = record["experiment_id"]
    if not sums["passed"]:
        report["passed"] = False
        return _write_report(artifact_dir, report)
    if eid == "A08":
        scratch = a08_scratch or (artifact_dir.parent / f"_remerge_{record['run_id']}")
        try:
            report["reload"] = verify_adapter(artifact_dir, root, scratch)
        finally:
            if not keep_merged:
                shutil.rmtree(scratch, ignore_errors=True)
        report["passed"] = report["reload"]["exact_match"]
        return _write_report(artifact_dir, report)
    device = torch.device(device_name)
    dataset = load_dataset()
    ids = dataset.subset("dev", cfg.get("data", {}).get("limit_dev"))
    t = time.time()
    recipe = load_gliner_model(artifact_dir, cfg, dataset, device) if eid == "A06" else load_model(artifact_dir, device)
    report["reload"] = {"strict_load": True, "seconds": round(time.time() - t, 1)}
    preds, timing = predict_articles(recipe, cfg, dataset, ids, root, device)
    report["prediction_seconds"] = round(sum(x["seconds"] for x in timing), 1)
    if run_dir is None:
        found = list(outputs_root(root).glob(f"{eid}_*/run_{record['run_id']}"))
        run_dir = found[0] if found else None
    ev = eval_config(root)
    metrics = evaluate(preds, dataset, ids, ev)[0]
    report["dev_reloaded"] = headline(metrics)
    recorded_dev = record.get("dev") or {}
    delta = abs(report["dev_reloaded"]["strict_micro_f1"] - float(recorded_dev.get("strict_micro_f1", -1)))
    report["dev_recorded_strict_micro_f1"] = recorded_dev.get("strict_micro_f1")
    report["abs_delta_strict_micro_f1"] = round(delta, 6)
    rec_path = Path(run_dir) / "predictions/dev_predictions.jsonl" if run_dir else None
    if rec_path and rec_path.exists():
        recorded = {r["article_id"]: r for r in iter_jsonl(rec_path)}
        report["comparison"] = compare_predictions(preds, recorded, ids)
        exact = report["comparison"]["exact_match"]
    else:
        report["comparison"] = "N/A: recorded Dev predictions not found; compared metrics only"
        exact = delta == 0
    report["tolerance_f1"] = tolerance_f1
    report["passed"] = bool(exact or (tolerance_f1 > 0 and delta <= tolerance_f1))
    return _write_report(artifact_dir, report)


def _write_report(artifact_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    from se363_experiment_a.runs import utc_now

    report["ended_at"] = utc_now()
    target = Path(artifact_dir) / "verification" / f"reload_{report['device']}_{time.strftime('%Y%m%dT%H%M%S')}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True, default=str) + "\n")
    report["report_path"] = str(target)
    return report
