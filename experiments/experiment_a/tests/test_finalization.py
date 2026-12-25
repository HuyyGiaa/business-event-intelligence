"""Seed override, model artifact checksums and reload of a BiLSTM-CRF, and the frozen-manifest gate of Test."""

from __future__ import annotations

import json

import pytest
import torch

from se363_experiment_a import artifacts, final_test
from se363_experiment_a import config as config_mod
from se363_experiment_a.recipes.taggers import BiLSTMRecipe
from se363_experiment_a.vocab import Vocabulary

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
seed = 319
[hardware]
device = "cuda"
[profiles.smoke]
hardware = { device = "cpu", allow_cpu = true }
"""


def test_seed_override_changes_only_the_seed(tmp_path, monkeypatch):
    p = tmp_path / "c.toml"
    p.write_text(CFG)
    monkeypatch.delenv("SE363_SEED", raising=False)
    base = config_mod.load(p, "smoke")
    monkeypatch.setenv("SE363_SEED", "2")
    over = config_mod.load(p, "smoke")
    assert base["training"]["seed"] == 319 and over["training"]["seed"] == 2
    assert over["_meta"]["seed_override"] == {"configured": 319, "used": 2, "source": "SE363_SEED"}
    assert over["_meta"]["resolved_sha256"] != base["_meta"]["resolved_sha256"]
    strip = lambda c: {k: v for k, v in c.items() if k not in ("_meta", "training")}  # noqa: E731
    assert strip(base) == strip(over)
    assert {k: v for k, v in over["training"].items() if k != "seed"} == {
        k: v for k, v in base["training"].items() if k != "seed"
    }


def test_seed_override_rejected_without_training(tmp_path, monkeypatch):
    p = tmp_path / "c.toml"
    p.write_text(CFG.split("[training]")[0] + "[hardware]\nrequires_gpu = false\n")
    monkeypatch.setenv("SE363_SEED", "2")
    with pytest.raises(config_mod.ConfigError):
        config_mod.load(p, "smoke")
    monkeypatch.setenv("SE363_SEED", "two")
    with pytest.raises(config_mod.ConfigError):
        config_mod.load(tmp_path / "c.toml", "smoke")


def test_artifact_sums_detect_change_and_extra_files(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub/b.txt").write_text("y")
    artifacts.write_sums(tmp_path)
    assert artifacts.check_sums(tmp_path)["passed"]
    (tmp_path / "verification").mkdir()
    (tmp_path / "verification/r.json").write_text("{}")  # reports are written after export
    assert artifacts.check_sums(tmp_path)["passed"]
    (tmp_path / "c.txt").write_text("z")
    assert artifacts.check_sums(tmp_path)["unlisted"] == ["c.txt"]
    (tmp_path / "c.txt").unlink()
    (tmp_path / "a.txt").write_text("changed")
    assert artifacts.check_sums(tmp_path)["mismatched"] == ["a.txt"]


def test_bilstm_reload_from_safetensors_is_identical(tmp_path):
    from se363_experiment_a.adapters.word_tagging import FieldDoc, RegexSegmenter

    cfg = {"embedding_dim": 8, "hidden_size": 6, "num_layers": 1, "dropout": 0.0, "min_freq": 1}
    vocab = Vocabulary(["<pad>", "<unk>", "fpt", "lãi", "tỷ", "đồng"])
    torch.manual_seed(0)
    a = BiLSTMRecipe.for_inference(cfg, vocab, torch.device("cpu"), 2)
    meta = {"experiment_id": "A01"}
    info = artifacts._save_weights(a.model.state_dict(), tmp_path / "model.safetensors", meta)
    from safetensors.torch import load_file

    b = BiLSTMRecipe.for_inference(cfg, vocab, torch.device("cpu"), 2)
    b.model.load_state_dict(load_file(str(tmp_path / "model.safetensors")), strict=True)
    text = "FPT lãi 5 tỷ đồng"
    doc = FieldDoc("x" * 64, "title", text, RegexSegmenter().segment([("x" * 64, "title", text)])[0])
    a.model.eval(), b.model.eval()
    assert a.predict_docs([doc]) == b.predict_docs([doc])
    assert info["tensors"] == len(a.model.state_dict())


def test_compare_predictions_counts_differences():
    e = {"field": "title", "start": 0, "end": 3, "label": "COMPANY"}
    f = {"field": "title", "start": 4, "end": 7, "label": "MONEY"}
    rec = {"a": {"entities": [e]}, "b": {"entities": [e, f]}}
    new = {"a": {"entities": [e]}, "b": {"entities": [e]}}
    out = artifacts.compare_predictions(new, rec, ["a", "b"])
    assert out["articles_differing"] == 1 and out["entities_only_recorded"] == 1 and not out["exact_match"]
    assert artifacts.compare_predictions(rec, rec, ["a", "b"])["exact_match"]


def test_test_split_is_locked_without_frozen_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "outputs"))
    with pytest.raises(final_test.FrozenManifestError):
        final_test.load_frozen(tmp_path)
    with pytest.raises(final_test.FrozenManifestError):
        final_test.predict(tmp_path, "A01", "cpu")


def test_frozen_manifest_tamper_is_detected(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "outputs"))
    d = final_test.final_dir(tmp_path)
    d.mkdir(parents=True)
    path = d / final_test.FROZEN_NAME
    path.write_text(json.dumps({"experiments": {}}))
    from se363_nlp_core.io import sha256_file

    (d / f"{final_test.FROZEN_NAME}.sha256").write_text(f"{sha256_file(path)}  x\n")
    assert final_test.load_frozen(tmp_path)["_sha256"] == sha256_file(path)
    path.write_text(json.dumps({"experiments": {"A01": {}}}))
    with pytest.raises(final_test.FrozenManifestError):
        final_test.load_frozen(tmp_path)


def test_freeze_requires_dev_only_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "outputs"))
    sel = tmp_path / "sel.json"
    sel.write_text(json.dumps({"champion": "A03", "runner_up": "A06", "decided_on": "dev", "test_seen": True}))
    official = {e: {} for e in final_test.EXPERIMENTS}
    with pytest.raises(final_test.FrozenManifestError):
        final_test.freeze(tmp_path, official, sel)
    with pytest.raises(final_test.FrozenManifestError):
        final_test.freeze(tmp_path, {"A01": {}}, sel)
