from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
import torch

from se363_experiment_a.adapters.word_tagging import RegexSegmenter, build_docs
from se363_experiment_a.data import RepoPaths, repo_root
from se363_experiment_a.recipes.gliner_ner import GlinerRecipe
from tests.test_adapters import FakeTokenizer

LABELS = {"COMPANY": "company", "PERSON": "person", "LOCATION": "location", "MONEY": "money"}


class FakeGliner:
    """Finds 'FPT' (company) and 'Đà Nẵng' (location) in each window text, like GLiNER's output format."""

    def __init__(self):
        self.config = SimpleNamespace(max_len=12, max_width=12)
        self.data_processor = SimpleNamespace(transformer_tokenizer=FakeTokenizer())
        self.calls = []

    def eval(self):
        return self

    def inference(self, texts, labels, flat_ner=True, threshold=0.5, batch_size=8):
        self.calls.append(len(texts))
        out = []
        for t in texts:
            ents = [
                {"start": m.start(), "end": m.end(), "text": m.group(), "label": "company", "score": 0.9}
                for m in re.finditer(r"FPT", t)
            ]
            ents += [
                {"start": m.start(), "end": m.end(), "text": m.group(), "label": "location", "score": 0.9}
                for m in re.finditer(r"Đà Nẵng", t)
            ]
            out.append(ents)
        return out


def test_gliner_windows_shift_offsets_and_drop_window_duplicates(dataset):
    docs, _ = build_docs(dataset, dataset.dev_ids, RegexSegmenter())
    model = FakeGliner()
    recipe = GlinerRecipe(model, dataset, [], docs, dataset.dev_ids, LABELS, 0.5, torch.device("cpu"), 2, 4, 4)
    assert all(len(w) <= 12 for d in docs for w in recipe.windows(d))
    preds = recipe.predict(dataset.dev_ids, docs)
    assert recipe.stats["dropped_not_owner_window"] > 0  # overlapping windows saw the same mention
    for aid in dataset.dev_ids:
        art = dataset.articles[aid]
        ents = preds[aid]["entities"]
        keys = [(e["field"], e["start"], e["end"]) for e in ents]
        assert len(keys) == len(set(keys))
        for e in ents:
            assert art.text(e["field"])[e["start"] : e["end"]] == e["text"]
        fpt = [e for e in ents if e["text"] == "FPT"]
        assert len(fpt) == art.title.count("FPT") + art.clean_content.count("FPT")


def test_qwen_pipeline_end_to_end_with_scripted_backend(dataset, tmp_path, monkeypatch):
    from se363_experiment_a import config as config_mod
    from se363_experiment_a.generative import ScriptedBackend
    from se363_experiment_a.qwen import baseline_config_for_run, fewshot_prompt, run_generation
    from se363_experiment_a.runs import Run

    root = repo_root()
    if not RepoPaths(root).baseline_config.exists():
        pytest.skip("baseline config not available")
    monkeypatch.setenv("SE363_OUTPUTS", str(tmp_path / "out"))
    p = tmp_path / "c.toml"
    p.write_text(
        '[experiment]\nid="A07"\nname="qwen3_few_shot"\napproach="a"\narchitecture="b"\nresearch_question="c"\n'
    )
    cfg = config_mod.load(p, "smoke")
    run = Run.create(tmp_path, cfg, "smoke", run_id="q")
    fake = tmp_path / "articles.jsonl"
    fake.write_text("")
    base = (root / "experiments/initial_baseline/prompts/a0_ner_v1.md").read_text()
    prompt = fewshot_prompt(base, dataset, dataset.train_ids[:1])
    assert "## Example 1" in prompt and dataset.articles[dataset.train_ids[0]].title in prompt
    config = baseline_config_for_run(root, run, prompt, {"runtime": {"n_ctx": 16384}}, fake, fake)
    assert config.runtime.n_ctx == 16384 and config.generation.max_tokens["a0"] == 3072  # A00 value kept
    backend = ScriptedBackend(lambda t: len(t) // 3)
    arts = [dataset.articles[a] for a in dataset.dev_ids]
    rows, preds = run_generation(config, backend, run, arts)
    assert [p["status"] for p in preds] == ["ok"] * len(arts) and all(not p["entities"] for p in preds)
    rows2, _ = run_generation(config, backend, run, arts)  # resumed from the checkpoint: nothing regenerated
    assert [r["key"] for r in rows2] == [r["key"] for r in rows]


@pytest.mark.slow
def test_a00_recomputation_matches_initial_baseline():
    from se363_experiment_a.a00 import load_a0, recompute_and_compare
    from se363_experiment_a.data import load_repo
    from se363_experiment_a.evaluation import eval_config

    root = repo_root()
    if not (RepoPaths(root).a0_baseline_dir / "SHA256SUMS").exists():  # GPU instances get only a0_raw_outputs
        pytest.skip("Initial Baseline artifacts not available on this machine")
    ds = load_repo(root)
    result = recompute_and_compare(load_a0(root), ds, ds.dev_ids, eval_config(root))
    assert (
        result["identical"]
        and result["metrics"]["strict_micro"]["f1"] == load_a0(root)["metrics"]["strict_micro"]["f1"]
    )
