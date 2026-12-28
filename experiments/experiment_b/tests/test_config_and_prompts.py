import hashlib

import pytest
from conftest import ROOT

from se363_experiment_b import config as config_mod
from se363_experiment_b import prompting
from se363_experiment_b.runner import BASELINE_CONFIG, MethodInputs, b0_config, first_pass_requests

B0_PROMPT = ROOT / "experiments/initial_baseline/prompts/b0_events_v1.md"


def test_b01_prompt_identical_to_b0():
    assert prompting.B01_PROMPT.read_bytes() == B0_PROMPT.read_bytes()


def test_b07_pass1_keeps_b0_guidelines_verbatim():
    b0 = B0_PROMPT.read_text(encoding="utf-8")
    p1 = prompting.B07_PASS1.read_text(encoding="utf-8")
    marker = "# Frozen guideline excerpts"
    assert marker in b0 and b0[b0.index(marker) :] in p1


@pytest.mark.parametrize("eid", ["B05", "B06"])
def test_fixed_hyperparameters(eid):
    cfg = config_mod.load(eid, "full")
    t = cfg["training"]
    expected = {"B05": (30, 4), "B06": (12, 3)}[eid]
    assert (t["epochs"], t["patience"], t["lr"], t["seed"]) == (*expected, 1e-4, 2)
    assert t["selection"] == "val_loss"


def test_seed_override_refused(monkeypatch):
    monkeypatch.setenv("SE363_SEED", "3")
    with pytest.raises(config_mod.ConfigError):
        config_mod.load("B06", "full")


def test_b06_inference_matches_b01():
    b01, b06 = config_mod.load("B01", "full"), config_mod.load("B06", "full")
    assert b01["baseline_overrides"] == b06["baseline_overrides"]
    assert b01["inference"]["seed"] == b06["inference"]["seed"] == 318
    assert b01["model"]["revision"] == b06["model"]["revision"]


def test_all_prompting_configs_use_seed_318_and_no_test():
    for eid in ("B01", "B02", "B03", "B04", "B07"):
        cfg = config_mod.load(eid, "full")
        assert cfg["inference"]["seed"] == 318
        assert "test" not in cfg["data"]["eval_splits"]
    assert config_mod.load("B04", "full")["data"]["eval_splits"] == ["dev"]


def test_sft_requests_identical_to_zero_shot(ds, qwen_count):
    from se363_experiment_b.runner import b0_plans

    count, _ = qwen_count
    arts = [ds.articles[a] for a in ds.ids("dev")[:20]]
    plans = b0_plans(ROOT, arts, count)
    system = prompting.B01_PROMPT.read_text(encoding="utf-8")
    zs = first_pass_requests(MethodInputs("zero_shot", system), arts, plans, "fp")
    sft = first_pass_requests(MethodInputs("sft", system), arts, plans, "fp")
    assert [(r.prompt, r.schema_task) for r in zs] == [(r.prompt, r.schema_task) for r in sft]


def test_render_with_demos_puts_demos_before_the_article():
    out = prompting.render_with_demos("SYS", [("U1", "A1"), ("U2", "A2")], "QUERY")
    assert out.index("SYS") < out.index("U1") < out.index("A1") < out.index("U2") < out.index("QUERY")
    assert "<think>" not in out[out.index("SYS") : out.index("QUERY")]  # demo answers carry no think block
    assert out.count("<|im_start|>assistant") == 3  # two demo answers + the generation turn


def test_baseline_config_unchanged_settings():
    cfg = b0_config(ROOT)
    assert cfg.runtime.n_ctx == 8192
    assert (ROOT / BASELINE_CONFIG).exists()
    assert hashlib.sha256(B0_PROMPT.read_bytes()).hexdigest().startswith("70c576ee")
