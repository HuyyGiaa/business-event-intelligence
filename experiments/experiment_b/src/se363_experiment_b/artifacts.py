"""Model artifacts of Experiment B and their reload verification, in Experiment A's layout and with its helpers
(``write_sums``, ``check_sums``, ``verification/reload_<device>_<time>.json`` reports outside SHA256SUMS):

``experiments/model_artifacts/experiment_b/<ID>_<name>/<run_id>__<variant>/`` (``variant`` = ``inner`` or
``refit``: the two phases never share a directory; never versioned in git; ``SE363_ARTIFACTS`` overrides the root)

```
B05  model/ (model.safetensors, config.json, generation_config.json)  tokenizer.json (extended ViT5 tokenizer)
B06  adapter/ (adapter_config.json, adapter_model.safetensors)  base/ (config.json, generation_config.json,
     tokenizer files of the pinned base revision; the base weights are NOT copied: they are restored from the
     pinned revision and verified against its file digests)
both config.json (resolved run configuration)  artifact_manifest.json  README.md  metrics/  SHA256SUMS  verification/
```

Verification. On the GPU instance before packaging (same device type as training): strict reload of the export,
tensor equality with the phase's selected checkpoint, and (B05) greedy Dev generation compared with the run's
Dev predictions. Locally after download: checksums, and for B05 a CPU reload with generation on a few Dev
articles (floating-point differences between GPU and CPU are reported, not hidden); for B06 a structural check
of the adapter against the pinned base configuration (the base weights stay on the instance)."""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from se363_experiment_a.artifacts import _write_report, check_sums, write_sums
from se363_nlp_core.io import iter_jsonl, sha256_file

__all__ = ["artifact_dir", "artifacts_root", "check_sums", "finish_export", "verify", "write_sums"]

MANIFEST = "artifact_manifest.json"
BASE_FILES = (
    "config.json",
    "generation_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
    "LICENSE",
)


def artifacts_root(root: Path) -> Path:
    return Path(os.environ.get("SE363_ARTIFACTS", root / "experiments/model_artifacts")) / "experiment_b"


def artifact_dir(root: Path, manifest: Mapping[str, Any], variant: str) -> Path:
    if variant not in ("inner", "refit"):
        raise ValueError(variant)
    return (
        artifacts_root(root)
        / f"{manifest['experiment_id']}_{manifest['experiment_name']}"
        / f"{manifest['run_id']}__{variant}"
    )


def existing_ok(out: Path, run_id: str, variant: str) -> bool:
    """Resume: an export that already exists is reused only when it is complete and from this run."""
    if not (out / MANIFEST).exists():
        if out.exists():
            raise FileExistsError(f"incomplete artifact directory (inspect, do not overwrite): {out}")
        return False
    record = json.loads((out / MANIFEST).read_text(encoding="utf-8"))
    if record["run_id"] != run_id or record["variant"] != variant or not check_sums(out)["passed"]:
        raise FileExistsError(f"artifact {out} exists from another run/variant or fails its checksums")
    return True


README = """# {eid} artifact ({variant})

Run `{run_id}`, phase `{variant}` ({phase_note}). Scores of this model are agreement with the owner-annotated
reference (single annotator, no inter-annotator agreement measured). Never versioned in git.

## Reload

```python
{reload}
```

Files and digests: `SHA256SUMS` (`sha256sum -c SHA256SUMS`). Verification reports: `verification/`.
"""

RELOAD_VIT5 = """
from transformers import T5ForConditionalGeneration
model = T5ForConditionalGeneration.from_pretrained("<artifact>/model")
from se363_experiment_b import vit5_tokenizer as vt
tok = vt.load_saved("<artifact>")   # extended ViT5 tokenizer (+ token_id_map.json for B05-R sentinel ids)
# generation: se363_experiment_b.pipeline.vit5_generate (greedy, B0 post-processing)"""

RELOAD_QWEN = """# base: {repo} @ {revision}; download it with experiments/experiment_b/vast/02_prepare_models.sh qwen
# (every pinned base file is checked against its digest), then:
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer
base = AutoModelForCausalLM.from_pretrained("<base>", dtype="bfloat16")
model = PeftModel.from_pretrained(base, "<artifact>/adapter")
tok = AutoTokenizer.from_pretrained("<artifact>/base")
# Dev/Test generation as in the run: vLLM BF16 with this adapter (LoRARequest), B01 prompt/decoding/chunks."""


def finish_export(
    out: Path,
    cfg: Mapping[str, Any],
    run_manifest: Mapping[str, Any],
    variant: str,
    training: Mapping[str, Any],
    extra: Mapping[str, Any],
    weights: Path,
) -> dict[str, Any]:
    """Common files of an export, then SHA256SUMS (Experiment A's ``write_sums``)."""
    eid = run_manifest["experiment_id"]
    (out / "metrics").mkdir(parents=True, exist_ok=True)
    (out / "metrics" / f"training_summary_{variant}.json").write_text(
        json.dumps(training, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    public_cfg = {k: v for k, v in cfg.items() if k != "_meta"}
    (out / "config.json").write_text(json.dumps(public_cfg, indent=2, sort_keys=True, default=str) + "\n", "utf-8")
    record = {
        "kind": "se363-experiment-b-model-artifact",
        "experiment_id": eid,
        "experiment_name": run_manifest["experiment_name"],
        "run_id": run_manifest["run_id"],
        "variant": variant,
        "seed": run_manifest.get("seed"),
        "base": {"repo": cfg["model"]["repo"], "revision": cfg["model"]["revision"]},
        "weights": {
            "path": str(weights.relative_to(out)),
            "sha256": sha256_file(weights),
            "bytes": weights.stat().st_size,
        },
        "best_epoch": training.get("best_epoch"),
        "epochs_run": training.get("epochs_run"),
        "train_articles": extra.get("train_articles"),
        **{k: v for k, v in extra.items() if k != "train_articles"},
        "reference_note": (
            "owner-annotated reference (initial labels LLM-assisted; all 1,150 articles reviewed and corrected by the "
            "project owner, owner attestation 2026-12-28); single annotator, no inter-annotator agreement measured"
        ),
    }
    (out / MANIFEST).write_text(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")
    reload = RELOAD_VIT5 if eid in ("B05", "B05R") else RELOAD_QWEN.format(**cfg["model"])
    note = "inner-train, checkpoint selected on inner-val loss" if variant == "inner" else "refit on all of Train"
    (out / "README.md").write_text(
        README.format(eid=eid, variant=variant, run_id=run_manifest["run_id"], phase_note=note, reload=reload), "utf-8"
    )
    write_sums(out)
    return {
        "dir": str(out),
        "sha256sums": sha256_file(out / "SHA256SUMS"),
        "weights_sha256": record["weights"]["sha256"],
    }


def copy_base_files(base: Path, out: Path) -> dict[str, str]:
    out.mkdir(parents=True, exist_ok=True)
    copied = {}
    for name in BASE_FILES:
        if (base / name).exists():
            shutil.copy2(base / name, out / name)
            copied[name] = sha256_file(out / name)
    return copied


# ---------------------------------------------------------------------------------------------- verification


def _tensors_equal(a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    import torch

    keys_a, keys_b = set(a), set(b)
    differing = [k for k in sorted(keys_a & keys_b) if not torch.equal(a[k].float().cpu(), b[k].float().cpu())]
    return {
        "tensors": len(keys_a & keys_b),
        "only_export": len(keys_a - keys_b),
        "only_checkpoint": len(keys_b - keys_a),
        "differing": len(differing),
        "equal": not differing and keys_a == keys_b,
    }


def _compare_events(new: list[Mapping[str, Any]], old: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    def key(p: Mapping[str, Any]) -> str:
        return json.dumps(p.get("events"), sort_keys=True, ensure_ascii=False)

    diff = [p["article_id"] for p in new if key(p) != key(old.get(p["article_id"], {}))]
    return {"articles": len(new), "articles_differing": len(diff), "exact_match": not diff}


def verify(
    artifact: Path,
    device_name: str = "cpu",
    run_dir: Path | None = None,
    dev_articles: int = 3,
    checkpoint: Path | None = None,
) -> dict[str, Any]:
    """Reload verification report (written to ``verification/``). ``checkpoint``: the phase's selected
    checkpoint (``checkpoints/<variant>/best.pt``) when it is available (on the instance)."""
    import torch
    from se363_experiment_a.runs import utc_now

    artifact = Path(artifact)
    report: dict[str, Any] = {"artifact": str(artifact), "device": device_name, "started_at": utc_now()}
    report["checksums"] = check_sums(artifact)
    if not report["checksums"]["passed"]:
        report["passed"] = False
        return _write_report(artifact, report)
    record = json.loads((artifact / MANIFEST).read_text(encoding="utf-8"))
    eid, variant = record["experiment_id"], record["variant"]
    ckpt = torch.load(checkpoint, map_location="cpu", weights_only=False)["model"] if checkpoint else None
    t = time.time()
    if eid in ("B05", "B05R"):
        report.update(_verify_vit5(artifact, device_name, run_dir, variant, dev_articles, ckpt))
    else:
        report.update(_verify_adapter(artifact, device_name, ckpt))
    report["seconds"] = round(time.time() - t, 1)
    return _write_report(artifact, report)


def _verify_vit5(art: Path, device_name: str, run_dir: Path | None, variant: str, n: int, ckpt: Any) -> dict[str, Any]:
    import torch
    from se363_experiment_a.data import load_dataset
    from transformers import T5ForConditionalGeneration

    from se363_experiment_b import vit5_tokenizer as vt
    from se363_experiment_b.pipeline import vit5_generate
    from se363_experiment_b.recipes.vit5_sft import Vit5Recipe

    device = torch.device(device_name)
    model, info = T5ForConditionalGeneration.from_pretrained(str(art / "model"), output_loading_info=True)
    strict = not any(info.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys"))
    model = model.to(device)
    tok = vt.load_saved(art)
    out: dict[str, Any] = {
        "reload": {
            "strict_load": strict,
            "loading_info": {k: list(v) for k, v in info.items()},
            "vocab_model": model.config.vocab_size,
            "vocab_tokenizer": tok.get_vocab_size(),
        }
    }
    if ckpt is not None:
        out["checkpoint_comparison"] = _tensors_equal(model.state_dict(), ckpt)
    ok = (
        strict
        and model.config.vocab_size == tok.get_vocab_size()
        and out.get("checkpoint_comparison", {}).get("equal", True)
    )
    if run_dir is not None and n > 0:
        cfg = json.loads((art / "config.json").read_text())
        summary = (
            json.loads((Path(run_dir) / "metrics/summary.json").read_text())
            if (Path(run_dir) / "metrics/summary.json").exists()
            else None
        )
        pre = (
            summary["input"]
            if summary
            else json.loads((Path(run_dir) / "metrics/gpu_preflight.json").read_text())["selected"]
        )
        recorded_path = Path(run_dir) / f"predictions/{variant}_dev_predictions.jsonl"
        if recorded_path.exists():
            recorded = {r["article_id"]: r for r in iter_jsonl(recorded_path)}
            ds = load_dataset("auto")
            ids = [a for a in ds.ids("dev") if a in recorded][:n]
            recipe = Vit5Recipe(model, [], [], device, int(pre["batch_tokens"]))
            _, preds = vit5_generate(ds, ids, recipe, tok, pre["window"], pre["overlap"], cfg["generation"])
            out["dev_regeneration"] = _compare_events(preds, recorded)
            out["dev_regeneration"]["note"] = "reported only (GPU/CPU decoding is not bit-deterministic)"
            # Reported, not a pass condition: greedy GPU decoding is not bit-deterministic (Experiment A06 differed
            # on 2/115 Dev articles after reload); the pass condition is the strict load + tensor equality.
    out["passed"] = bool(ok)
    return out


def _verify_adapter(art: Path, device_name: str, ckpt: Any) -> dict[str, Any]:
    from safetensors.torch import load_file

    cfg = json.loads((art / "config.json").read_text())
    acfg = json.loads((art / "adapter/adapter_config.json").read_text())
    base_cfg = json.loads((art / "base/config.json").read_text())
    tensors = load_file(str(art / "adapter/adapter_model.safetensors"))
    lora = cfg["lora"]
    layers = (cfg["model"].get("smoke_overrides") or {}).get("num_hidden_layers", base_cfg["num_hidden_layers"])
    structure = {
        "r": acfg.get("r") == lora["r"],
        "alpha": acfg.get("lora_alpha") == lora["alpha"],
        "targets": sorted(acfg.get("target_modules") or []) == sorted(lora["target_modules"]),
        "base_revision": acfg.get("revision") in (None, cfg["model"]["revision"]),
        "tensors": len(tensors),
        "layers": layers,
        "expected_tensors": 2 * len(lora["target_modules"]) * layers,
        "all_finite": all(bool(v.float().isfinite().all()) for v in tensors.values()),
    }
    ok = (
        all(structure[k] for k in ("r", "alpha", "targets", "base_revision", "all_finite"))
        and structure["tensors"] == structure["expected_tensors"]
    )
    out: dict[str, Any] = {"structure": structure}
    if ckpt is not None:
        export = {k.replace(".default", ""): v for k, v in tensors.items()}
        ref = {k.replace(".default", ""): v for k, v in ckpt.items()}
        out["checkpoint_comparison"] = _tensors_equal(export, ref)
        ok = ok and out["checkpoint_comparison"]["equal"]
    base = Path(os.environ.get("SE363_REPO_ROOT", ".")) / cfg["model"]["path"]
    if device_name == "cuda" and list(base.glob("*.safetensors")):
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM

        model = AutoModelForCausalLM.from_pretrained(str(base), dtype=torch.bfloat16).to("cuda")
        from peft import get_peft_model_state_dict

        peft = PeftModel.from_pretrained(model, str(art / "adapter"), is_trainable=False)
        loaded = _tensors_equal({k: v for k, v in get_peft_model_state_dict(peft).items()}, tensors)
        ids = torch.tensor([[1, 2, 3, 4]], device="cuda")
        logits = peft(input_ids=ids).logits
        out["peft_reload"] = {"loaded_equals_file": loaded, "finite_logits": bool(torch.isfinite(logits).all())}
        ok = ok and loaded["equal"] and out["peft_reload"]["finite_logits"]
        del peft, model
        torch.cuda.empty_cache()
    else:
        out["peft_reload"] = (
            "N/A here: the base weights are only on the GPU instance (restored from the pinned revision)"
        )
    out["passed"] = bool(ok)
    return out
