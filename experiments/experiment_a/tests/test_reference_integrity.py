"""Dev references are the original annotations: spans an adapter cannot represent still count as gold."""

from __future__ import annotations

import pytest
from se363_nlp_core.contracts import Article, ArticleAnnotation, EntityMention

from se363_experiment_a.adapters.word_tagging import RegexSegmenter, assemble_predictions, build_docs
from se363_experiment_a.data import Dataset
from se363_experiment_a.evaluation import evaluate
from tests.test_models_training import ev_config


def unalignable_dataset() -> Dataset:
    aid = "a" * 64
    title = "Made-by-FPT ra mắt"
    content = "Công ty FPT đạt 100 tỷ đồng."
    art = Article(aid, "synthetic", title, content, "2026-01-01")
    ents = (
        EntityMention("title", 8, 11, "COMPANY", "FPT"),  # inside the regex word "Made-by-FPT": not representable
        EntityMention("clean_content", 0, 11, "COMPANY", "Công ty FPT"),
        EntityMention("clean_content", 16, 27, "MONEY", "100 tỷ đồng"),
    )
    return Dataset("synthetic", [], [aid], {aid: art}, {aid: ArticleAnnotation(aid, ents)}, {aid: "g"}, {}, "memory")


def test_unalignable_gold_span_is_kept_as_reference_and_counted_as_miss():
    ds = unalignable_dataset()
    aid = ds.dev_ids[0]
    docs, rep = build_docs(ds, ds.dev_ids, RegexSegmenter())
    assert rep["round_trip"]["lost"] == 1  # reported by the adapter...
    preds = assemble_predictions(ds.dev_ids, docs, lambda d: d.tags)  # best possible word-level prediction
    metrics, _, _ = evaluate(preds, ds, ds.dev_ids, ev_config())
    strict = metrics["strict_micro"]
    assert len(ds.references[aid].entities) == 3  # ...but the reference is unchanged
    assert strict["tp"] + strict["fn"] == 3  # every original gold span is scored
    assert strict["fn"] >= 1 and strict["recall"] < 1.0


def test_gliner_checkpoint_digest_mismatch_is_refused(tmp_path):
    from se363_experiment_a.recipes.gliner_ner import CheckpointMismatch, verify_snapshot

    (tmp_path / "gliner_config.json").write_text("{}")
    (tmp_path / "model.safetensors").write_bytes(b"fine-tuned weights")
    with pytest.raises(CheckpointMismatch):
        verify_snapshot(tmp_path, "443d26d654e0324125a96bebd8e796c14ff2efe6")
    with pytest.raises(CheckpointMismatch):
        verify_snapshot(tmp_path, "0" * 40)
