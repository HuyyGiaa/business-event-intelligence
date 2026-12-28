"""Error-analysis package: statistics on synthetic rows; reproduction of the official counts when the runs exist."""

from pathlib import Path

import pandas as pd
import pytest

from se363_experiment_b.analysis import overlap, stats
from se363_experiment_b.analysis.systems import outputs


def _rows(tp, fp, fn):
    return [
        {"article_id": f"a{i}", "leakage_group": f"g{i // 2}", "typed_tp": t, "typed_fp": p, "typed_fn": n}
        for i, (t, p, n) in enumerate(zip(tp, fp, fn, strict=True))
    ]


def test_paired_bootstrap_identical_systems_is_zero():
    a = _rows([1, 0, 2, 1], [0, 1, 0, 1], [1, 1, 0, 0])
    r = stats.paired_bootstrap(a, a, 200, 1)
    assert r["difference"] == 0 and r["ci95"] == [0, 0] and r["share_le_0"] == 1.0 and r["units"] == 2


def test_paired_bootstrap_better_system_positive():
    a = _rows([2, 2, 2, 2], [0, 0, 0, 0], [0, 0, 0, 0])
    b = _rows([0, 1, 0, 1], [2, 1, 2, 1], [2, 1, 2, 1])
    r = stats.paired_bootstrap(a, b, 200, 1)
    assert r["difference"] > 0 and r["ci95"][0] > 0 and r["share_le_0"] == 0.0


def test_paired_bootstrap_needs_same_articles():
    with pytest.raises(ValueError):
        stats.paired_bootstrap(_rows([1], [0], [0]), _rows([1, 1], [0, 0], [0, 0]), 10, 1)


def test_overlap_counts():
    m = pd.DataFrame({"A": [True, True, False, False], "B": [True, False, True, False]}, index=list("wxyz"))
    s = overlap.overlap_summary(m)
    assert (s["found_by_none"], s["found_by_all"], s["found_by_exactly_one"]) == (1, 1, 2)
    rec = overlap.recoverable(m, "A", ["B"]).set_index("recovered_by")
    assert rec.loc["B", "anchor_fn"] == 2 and rec.loc["B", "recovered"] == 1


ROOT = Path(__file__).resolve().parents[3]
HAVE_RUNS = (outputs(ROOT) / "_dev_official").exists() and (ROOT / "data/phase3").exists()


@pytest.mark.skipif(not HAVE_RUNS, reason="official Experiment B runs / dataset not present")
def test_event_tables_reproduce_official_counts():
    from se363_experiment_a.data import load_repo

    from se363_experiment_b.analysis import events
    from se363_experiment_b.analysis.systems import load_systems, rescore_check
    from se363_experiment_b.runner import b0_config

    ds, ev = load_repo(ROOT), b0_config(ROOT).evaluation
    systems = load_systems(ROOT)
    assert all(r["identical"] for r in rescore_check(systems, ds, ev))
    refs, preds = events.all_tables(systems, ds, ev)
    assert events.check_counts(systems, refs, preds).identical.all()
