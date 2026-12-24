from __future__ import annotations

import json
import random

import pytest
import torch
from transformers import BertConfig, BertModel

from se363_experiment_a.adapters.subwords import SubwordEncoder
from se363_experiment_a.adapters.word_tagging import RegexSegmenter, build_docs
from se363_experiment_a.bio import TAGS
from se363_experiment_a.evaluation import evaluate
from se363_experiment_a.gpu import DeviceError, resolve_device
from se363_experiment_a.models.transformer_tagger import TransformerTagger
from se363_experiment_a.recipes.taggers import BiLSTMRecipe, TaggerRecipe
from se363_experiment_a.runs import Run
from se363_experiment_a.training import TrainConfig, Trainer, seed_everything
from tests.test_adapters import FakeTokenizer

EV = None


def ev_config():
    from se363_baseline.config import EvalConfig

    fields = EvalConfig.__dataclass_fields__
    kwargs = {}
    for name in fields:
        kwargs[name] = {
            "version": "test",
            "evidence_overlap_threshold": 0.5,
            "participant_weight": 0.1,
            "bootstrap_resamples": 20,
            "bootstrap_seed": 1,
            "bootstrap_unit": "article",
        }.get(name, (1.0, 2.0))
    return EvalConfig(**kwargs)


def tiny_bert() -> BertModel:
    cfg = BertConfig(
        vocab_size=64,
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=64,
    )
    return BertModel(cfg, add_pooling_layer=False)


@pytest.mark.parametrize("head", ["softmax", "crf"])
def test_transformer_tagger_heads_share_word_positions(dataset, head):
    seed_everything(0)
    docs, _ = build_docs(dataset, dataset.train_ids[:1], RegexSegmenter())
    enc = SubwordEncoder(FakeTokenizer(), 40, 4)
    model = TransformerTagger(tiny_bert(), len(TAGS), head, 0.0)
    recipe = TaggerRecipe(model, enc, docs, docs, dataset.train_ids[:1], torch.device("cpu"), 4, 4)
    batch = recipe.train_batches(1, random.Random(0))[0]
    loss = recipe.loss(batch)
    assert torch.isfinite(loss) and loss.requires_grad
    loss.backward()
    paths = model.decode(recipe._to(batch))
    assert [len(p) for p in paths] == [len(w.first_index) for w in batch]
    preds = recipe.predict(dataset.train_ids[:1], docs)
    for e in preds[dataset.train_ids[0]]["entities"]:
        assert dataset.articles[dataset.train_ids[0]].text(e["field"])[e["start"] : e["end"]] == e["text"]


def make_run(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    return Run.create(tmp_path, cfg, "smoke", run_id="r1")


def bilstm_cfg(**training):
    t = {
        "epochs": 3,
        "batch_size": 4,
        "grad_accum": 1,
        "lr": 1e-2,
        "seed": 5,
        "bf16": False,
        "patience": 5,
        "warmup_ratio": 0.0,
        "log_every_steps": 1,
    }
    t.update(training)
    return {
        "experiment": {
            "id": "A01",
            "name": "bilstm_crf",
            "approach": "x",
            "architecture": "x",
            "research_question": "x",
        },
        "training": t,
        "_meta": {"profile": "smoke", "resolved_sha256": "0" * 64, "source": "t"},
    }


def trained(dataset, tmp_path, monkeypatch, cfg, resume=False, run=None):
    seed_everything(cfg["training"]["seed"])
    seg = RegexSegmenter()
    tr, _ = build_docs(dataset, dataset.train_ids, seg)
    dv, _ = build_docs(dataset, dataset.dev_ids, seg)
    recipe = BiLSTMRecipe(
        {"embedding_dim": 8, "hidden_size": 8, "num_layers": 1, "dropout": 0.0, "min_freq": 1, "word_dropout": 0.1},
        tr,
        dv,
        dataset.dev_ids,
        torch.device("cpu"),
        4,
    )
    run = run or make_run(tmp_path, monkeypatch, cfg)
    trainer = Trainer(
        recipe,
        TrainConfig.from_dict(cfg["training"]),
        run,
        torch.device("cpu"),
        lambda p: evaluate(p, dataset, dataset.dev_ids, ev_config())[0],
    )
    return trainer, trainer.fit(resume=resume), run


def test_trainer_history_checkpoints_and_selection(dataset, tmp_path, monkeypatch):
    trainer, summary, run = trained(dataset, tmp_path, monkeypatch, bilstm_cfg())
    hist = [json.loads(x) for x in (run.dir / "metrics/training_history.jsonl").read_text().splitlines()]
    assert [h["epoch"] for h in hist] == [1, 2, 3]
    assert summary["best_epoch"] in {1, 2, 3} and (run.dir / "checkpoints/best.pt").exists()
    assert (run.dir / "checkpoints/last.pt").exists()
    assert summary["trainable_parameters"] == summary["total_parameters"] > 0
    assert summary["peak_gpu_allocated_gib"] is None  # CPU: N/A, never a made-up number


def test_resume_reproduces_uninterrupted_training(dataset, tmp_path, monkeypatch):
    cfg = bilstm_cfg(epochs=2)
    _, _, full_run = trained(dataset, tmp_path / "a", monkeypatch, cfg)
    full = [json.loads(x) for x in (full_run.dir / "metrics/training_history.jsonl").read_text().splitlines()]

    # Interrupt during epoch 2 (after its training steps, before its checkpoint is written).
    calls = {"n": 0}
    real = evaluate

    def flaky(p, *a):
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        return real(p, *a)

    monkeypatch.setitem(globals(), "evaluate", flaky)
    with pytest.raises(KeyboardInterrupt):
        trained(dataset, tmp_path / "b", monkeypatch, cfg)
    monkeypatch.setitem(globals(), "evaluate", real)
    run = Run.create(tmp_path / "b", cfg, "smoke", run_id="r1", resume=True)
    t2, summary, _ = trained(dataset, tmp_path / "b", monkeypatch, cfg, resume=True, run=run)
    assert summary["resumed"] and summary["epochs_run"] == 2
    assert t2.history[1]["train_loss"] == pytest.approx(full[1]["train_loss"], rel=1e-6)
    assert t2.history[1]["val_strict_micro_f1"] == full[1]["val_strict_micro_f1"]


def test_resume_refuses_changed_config(dataset, tmp_path, monkeypatch):
    _, _, run = trained(dataset, tmp_path, monkeypatch, bilstm_cfg(epochs=1))
    with pytest.raises(ValueError):
        trained(dataset, tmp_path, monkeypatch, bilstm_cfg(epochs=1, lr=5e-3), resume=True, run=run)


def test_no_silent_cpu_fallback():
    with pytest.raises(DeviceError):
        resolve_device("cpu", allow_cpu=False)
    if not torch.cuda.is_available():
        with pytest.raises(DeviceError):
            resolve_device("cuda", allow_cpu=True)
