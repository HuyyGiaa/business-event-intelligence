"""Pair rule of the official B05/B06 Dev comparison, on temporary fixture run directories (``tmp_path``).

The fixture predictions are the existing B00 Dev predictions ("inner") and an all-empty prediction set
("refit"), only so that the two variants give different scores; nothing is written under experiments/outputs."""

import json

import pytest
from conftest import ROOT
from se363_nlp_core.io import iter_jsonl, sha256_file

B00 = ROOT / "data/phase3/initial_baseline/dev_vllm_bf16/b0_predictions.jsonl"


def _run(tmp, eid, refit_completed, status="completed", profile="full"):
    d = tmp / f"{eid}_fixture" / f"run_fixture-{eid}-{profile}"
    (d / "predictions").mkdir(parents=True)
    (d / "metrics").mkdir()
    preds = list(iter_jsonl(B00))
    empty = [{**p, "events": []} for p in preds]
    for name, rows in (("inner_dev", preds), ("refit_dev", empty if refit_completed else None)):
        if rows is not None:
            (d / f"predictions/{name}_predictions.jsonl").write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
            )
    (d / "metrics/sft_pair_status.json").write_text(
        json.dumps({"experiment_id": eid, "refit_planned": True, "refit_completed": refit_completed})
    )
    (d / "run_manifest.json").write_text(json.dumps({"experiment_id": eid, "status": status, "profile": profile}))
    lines = [f"{sha256_file(p)}  {p.relative_to(d).as_posix()}" for p in sorted(d.rglob("*")) if p.is_file()]
    (d / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    return d


@pytest.fixture
def score(ds):
    from se363_experiment_b.sft_pair import score_pair

    return lambda b05, b06, out: score_pair(ROOT, b05, b06, official=out, dataset=ds)


@pytest.mark.parametrize(
    ("b05_refit", "b06_refit", "expected"),
    [(True, True, "refit"), (True, False, "inner"), (False, True, "inner"), (False, False, "inner")],
)
def test_pair_rule(tmp_path, score, b05_refit, b06_refit, expected):
    out = tmp_path / "_dev_official"
    res = score(_run(tmp_path, "B05", b05_refit), _run(tmp_path, "B06", b06_refit), out)
    assert res["official_variant"] == expected
    decision = json.loads((out / "pair_decision.json").read_text())
    assert decision["official_variant"] == expected
    f1 = res["dev"]["B05"]["typed_event_micro_f1"]
    assert (f1 == 0.0) if expected == "refit" else (f1 == 0.25)  # the official variant's file was scored
    assert set(res["dev"]) == {"B05", "B06"}
    assert (out / "SHA256SUMS").exists()


def test_decided_once(tmp_path, score):
    out = tmp_path / "_dev_official"
    b05, b06 = _run(tmp_path, "B05", True), _run(tmp_path, "B06", False)
    score(b05, b06, out)
    with pytest.raises(FileExistsError):
        score(b05, b06, out)


@pytest.mark.parametrize(("status", "profile"), [("smoke_completed", "smoke"), ("failed", "full")])
def test_refuses_runs_that_are_not_completed_full(tmp_path, score, status, profile):
    with pytest.raises(ValueError, match="not a completed full"):
        score(_run(tmp_path, "B05", True, status, profile), _run(tmp_path, "B06", True), tmp_path / "o")


def test_refuses_tampered_run(tmp_path, score):
    b05 = _run(tmp_path, "B05", True)
    (b05 / "metrics/sft_pair_status.json").write_text(json.dumps({"refit_completed": True, "x": 1}))
    with pytest.raises(ValueError, match="checksums"):
        score(b05, _run(tmp_path, "B06", True), tmp_path / "o")


def test_decision_written_before_scores_and_no_other_variant_scored(tmp_path, score):
    out = tmp_path / "_dev_official"
    score(_run(tmp_path, "B05", True), _run(tmp_path, "B06", False), out)
    metrics = json.loads((out / "B05/dev_metrics.json").read_text())
    assert metrics["variant"] == "inner"
    assert sorted(p.name for p in (out / "B05").iterdir()) == ["dev_article_metrics.jsonl", "dev_metrics.json"]
