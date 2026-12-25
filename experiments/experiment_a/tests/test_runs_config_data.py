from __future__ import annotations

import json
import tarfile

import pytest
from se363_baseline.guard import TestSplitLocked

from se363_experiment_a import config as config_mod
from se363_experiment_a.compare import collect, comparison_table
from se363_experiment_a.data import BUNDLE_MANIFEST, load_bundle
from se363_experiment_a.runs import Run, verify_checksums

CFG = """
[experiment]
id = "A01"
name = "bilstm_crf"
approach = "a"
architecture = "b"
research_question = "c"
[training]
epochs = 2
batch_size = 1
grad_accum = 1
lr = 0.1
seed = 1
[hardware]
device = "cuda"
[profiles.smoke]
hardware = { device = "cpu", allow_cpu = true }
training = { epochs = 1 }
"""


def write_cfg(tmp_path, text=CFG):
    p = tmp_path / "c.toml"
    p.write_text(text)
    return p


def test_profiles_are_explicit_and_merged(tmp_path, monkeypatch):
    monkeypatch.delenv("SE363_PROFILE", raising=False)
    p = write_cfg(tmp_path)
    with pytest.raises(config_mod.ConfigError):
        config_mod.load(p)
    smoke = config_mod.load(p, "smoke")
    full = config_mod.load(p, "full")
    assert smoke["training"]["epochs"] == 1 and full["training"]["epochs"] == 2
    assert smoke["_meta"]["resolved_sha256"] != full["_meta"]["resolved_sha256"]


def test_config_rejects_test_split_and_cpu_full_runs(tmp_path):
    with pytest.raises(config_mod.ConfigError):
        config_mod.load(write_cfg(tmp_path, CFG + '\n[data]\neval_split = "test"\n'), "smoke")
    with pytest.raises(config_mod.ConfigError):
        config_mod.load(write_cfg(tmp_path, CFG.replace('device = "cuda"', 'device = "cpu"')), "full")


def test_dataset_refuses_test(dataset):
    with pytest.raises(TestSplitLocked):
        dataset.ids("test")


def test_bundle_without_zero_test_certificate_is_refused(tmp_path):
    (tmp_path / BUNDLE_MANIFEST).write_text(json.dumps({"test_articles": 3, "files": {}, "source_sha256": {}}))
    with pytest.raises(TestSplitLocked):
        load_bundle(tmp_path)


def run_cfg(tmp_path):
    cfg = config_mod.load(write_cfg(tmp_path), "smoke")
    return cfg


def test_run_never_overwrites_checksums_and_package(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    cfg = run_cfg(tmp_path)
    run = Run.create(tmp_path, cfg, "smoke", run_id="x")
    with pytest.raises(FileExistsError):
        Run.create(tmp_path, cfg, "smoke", run_id="x")
    run.write_json("metrics/summary.json", {"a": 1})
    run.path("checkpoints/last.pt").write_bytes(b"weights")
    run.close("smoke_completed")
    assert verify_checksums(run.dir) == []
    assert "checkpoints/last.pt" in run.manifest["checkpoints"]
    (run.dir / "metrics/summary.json").write_text("{}")
    assert verify_checksums(run.dir) == ["metrics/summary.json"]
    pkg = run.package()
    names = tarfile.open(pkg).getnames()
    assert not any("/checkpoints/" in n for n in names) and any(n.endswith("run_manifest.json") for n in names)


def test_resume_requires_same_config(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    cfg = run_cfg(tmp_path)
    Run.create(tmp_path, cfg, "smoke", run_id="y")
    other = dict(cfg, _meta={**cfg["_meta"], "resolved_sha256": "f" * 64})
    with pytest.raises(ValueError):
        Run.create(tmp_path, other, "smoke", run_id="y", resume=True)
    assert Run.create(tmp_path, cfg, "smoke", run_id="y", resume=True).manifest["status"] == "running"


def summary(eid, f1):
    dev = {
        "strict_micro_precision": f1,
        "strict_micro_recall": f1,
        "strict_micro_f1": f1,
        "strict_macro_f1": f1,
        "overlap_micro_f1": f1,
        "overlap_macro_f1": f1,
        **{f"{lab}_f1": f1 for lab in ("COMPANY", "PERSON", "LOCATION", "MONEY")},
    }
    return {
        "experiment_id": eid,
        "approach": "x",
        "run_id": "r",
        "kind": "full",
        "dev": dev,
        "latency": {},
        "model": {},
        "training": None,
    }


def test_a09_uses_only_comparable_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    base = tmp_path / "out/experiment_a"
    for eid, kind, status, f1, seed, rid in (
        ("A01", "smoke", "smoke_completed", 0.9, 2, "1"),
        ("A02", "full", "completed", 0.7, 2, "1"),
        ("A02", "full", "completed", 0.99, 319, "2"),  # newer and better, but not the official seed
        ("A03", "full", "failed", 0.8, 2, "1"),
    ):
        d = base / f"{eid}_x/run_{rid}"
        (d / "metrics").mkdir(parents=True)
        (d / "run_manifest.json").write_text(
            json.dumps(
                {
                    "experiment_id": eid,
                    "run_id": rid,
                    "kind": kind,
                    "status": status,
                    "comparable": kind == "full",
                    "seed": seed,
                }
            )
        )
        (d / "metrics/summary.json").write_text(json.dumps(summary(eid, f1)))
    status, selected = collect(tmp_path)
    states = dict(zip(status.experiment_id, status.state, strict=True))
    assert states["A01"].startswith("implementation ready, smoke-tested")
    assert states["A02"] == "training/evaluation completed"
    assert states["A03"].startswith("incomplete") and states["A00"] == "not run"
    table = comparison_table(selected)
    assert table.experiment_id.tolist() == ["A02"] and table.strict_micro_f1.tolist() == [0.7]


def test_gpu_smoke_profile_needs_cuda_and_every_experiment_has_one(tmp_path):
    from pathlib import Path

    with pytest.raises(config_mod.ConfigError):
        config_mod.load(
            write_cfg(tmp_path, CFG + "\n[profiles.gpu_smoke]\nhardware = { allow_cpu = true }\n"), "gpu_smoke"
        )
    for p in sorted(Path(__file__).parents[1].glob("configs/a0[1-8]_*.toml")):
        cfg = config_mod.load(p, "gpu_smoke")
        assert cfg["hardware"]["device"] == "cuda" and not cfg["hardware"].get("allow_cpu")
        assert cfg.get("inference", {}).get("backend", "vllm") == "vllm"
        assert cfg["model"].get("smoke_overrides") is None  # real checkpoints


def test_a02_a03_differ_only_in_head():
    from pathlib import Path

    base = Path(__file__).parents[1] / "configs"
    for profile in ("smoke", "gpu_smoke", "full"):
        a, b = (config_mod.load(base / n, profile) for n in ("a02_phobert_softmax.toml", "a03_phobert_crf.toml"))
        for c in (a, b):
            c.pop("_meta"), c.pop("experiment")
        assert a["model"].pop("head") == "softmax" and b["model"].pop("head") == "crf"
        assert a == b


def test_package_refuses_token_like_strings(tmp_path, monkeypatch):
    from se363_experiment_a.runs import SecretLeak

    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    run = Run.create(tmp_path, run_cfg(tmp_path), "smoke", run_id="z")
    run.path("logs/x.log").write_text("token=hf_" + "A" * 34 + "\n")  # synthetic, not a real token
    run.close("smoke_completed")
    with pytest.raises(SecretLeak):
        run.package()
