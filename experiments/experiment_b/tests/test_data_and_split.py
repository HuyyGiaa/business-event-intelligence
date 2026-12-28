import pytest
from conftest import ROOT

from se363_experiment_b import data as data_mod
from se363_experiment_b.data import DataB, TestSplitLocked, load_inner_split


def test_test_split_locked(ds, assets):
    tr, va, m = load_inner_split(ds, ROOT)
    with pytest.raises(TestSplitLocked):
        DataB(ds, tr, va, m).ids("test")


def test_inner_split_partition_and_groups(ds, assets):
    tr, va, m = load_inner_split(ds, ROOT)
    assert len(tr) == 736 and len(va) == 184
    assert set(tr) | set(va) == set(ds.train_ids) and not set(tr) & set(va)
    assert not {ds.groups[a] for a in tr} & {ds.groups[a] for a in va}
    assert m["seed"] == 2


def test_inner_val_is_not_dev(ds, assets):
    _, va, _ = load_inner_split(ds, ROOT)
    assert not set(va) & set(ds.dev_ids)


def test_no_test_article_in_assets(ds, assets):
    import json

    test_ids = {
        json.loads(x)["article_id"] for x in (ROOT / "data/phase3/splits/v1/test.jsonl").read_text().splitlines() if x
    }
    for name in (data_mod.INNER_SPLIT, data_mod.DEMOS, data_mod.NER_CANDIDATES, data_mod.VIT5_TOKENS):
        text = (data_mod.assets_dir(ROOT) / name).read_text(encoding="utf-8")
        assert not any(t in text for t in test_ids), name
    manifest = json.loads((data_mod.assets_dir(ROOT) / data_mod.ASSETS_MANIFEST).read_text())
    assert manifest["test_articles"] == 0


def test_asset_never_overwritten_with_different_content(tmp_path):
    data_mod.write_asset(tmp_path, "x.json", {"a": 1})
    data_mod.write_asset(tmp_path, "x.json", {"a": 1})  # same content: fine
    with pytest.raises(FileExistsError):
        data_mod.write_asset(tmp_path, "x.json", {"a": 2})
