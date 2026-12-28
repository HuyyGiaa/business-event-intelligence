"""Tests run on the repository data (Train/Dev only). Tests that need data, models or built assets are skipped
when those are absent (public checkout without data)."""

from __future__ import annotations

import pytest
from se363_experiment_a.data import repo_root

ROOT = repo_root()
QWEN = ROOT / "data/models/Qwen3-4B/1cfa9a7208912126459214e8b04321603b3df60c"
VIT5 = ROOT / "data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"


@pytest.fixture(scope="session")
def ds():
    from se363_experiment_a.data import load_repo

    try:
        return load_repo(ROOT)
    except (FileNotFoundError, OSError) as exc:
        pytest.skip(f"repository data not available: {exc}")


@pytest.fixture(scope="session")
def assets(ds):
    from se363_experiment_b import data as data_mod

    try:
        return {
            "split": data_mod.read_asset(data_mod.INNER_SPLIT, ROOT),
            "demos": data_mod.read_asset(data_mod.DEMOS, ROOT),
            "ner": data_mod.read_asset(data_mod.NER_CANDIDATES, ROOT),
            "vit5": data_mod.read_asset(data_mod.VIT5_TOKENS, ROOT),
        }
    except FileNotFoundError as exc:
        pytest.skip(f"assets not built: {exc}")


@pytest.fixture(scope="session")
def qwen_count():
    if not QWEN.exists():
        pytest.skip("Qwen3-4B tokenizer not available")
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(QWEN))
    return lambda t: len(tok(t, add_special_tokens=False)["input_ids"]), tok


@pytest.fixture(autouse=True)
def _no_campaign_env(monkeypatch):
    """On a GPU instance common.sh exports the real deadline and control file: tests use their own."""
    monkeypatch.delenv("SE363_DEADLINE_UTC", raising=False)
    monkeypatch.delenv("SE363_CONTROL_FILE", raising=False)
