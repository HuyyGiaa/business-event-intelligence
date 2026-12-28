from conftest import ROOT

from se363_experiment_b.data import load_inner_split
from se363_experiment_b.demos import MAX_DEMO_TOKENS, MAX_TOTAL_TOKENS


def test_b02_fixed_demos_from_inner_train(ds, assets):
    tr, _, _ = load_inner_split(ds, ROOT)
    fixed = assets["demos"]["b02_fixed"]
    assert len(fixed["demos"]) == 3 and set(fixed["demos"]) <= set(tr)
    events = [ds.references[d].events for d in fixed["demos"]]
    assert len(events[0]) == 0  # demo 1: zero events
    assert len({e.event_type for e in events[1]}) >= 2  # demo 2: several types
    assert any(not e.participants for e in events[2])  # demo 3: an event without participants
    assert all(t <= MAX_DEMO_TOKENS for t in fixed["demo_tokens"].values())
    assert fixed["total_tokens"] <= MAX_TOTAL_TOKENS


def test_b03_pool_excludes_inner_val_dev_same_group_and_self(ds, assets):
    tr, va, _ = load_inner_split(ds, ROOT)
    table = assets["demos"]["b03_retrieval"]
    assert set(table["inner_val"]) == set(va) and set(table["dev"]) == set(ds.dev_ids)
    for split, pool in (("inner_val", set(tr)), ("dev", set(ds.train_ids))):
        for aid, entry in table[split].items():
            assert aid not in entry["demos"]
            assert set(entry["demos"]) <= pool  # never inner-val (for inner-val) and never Dev
            assert all(ds.groups[d] != ds.groups[aid] for d in entry["demos"])
            assert entry["demo_tokens"] <= MAX_TOTAL_TOKENS


def test_b04_candidates_cover_dev(ds, assets):
    assert set(assets["ner"]["articles"]) == set(ds.dev_ids)
