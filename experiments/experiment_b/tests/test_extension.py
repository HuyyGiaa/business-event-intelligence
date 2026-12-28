"""Experiment B Extension: BX01 candidate filter and union, verifier output parsing; BX02 type definitions,
negative sampling, merge rule and training pairs (synthetic articles, no model)."""

import json

from se363_baseline.runner import postprocess_b0
from se363_nlp_core.contracts import Article

from se363_experiment_b import bx02, extension
from se363_experiment_b import config as config_mod
from se363_experiment_b.prompting import B01_PROMPT

TEXT = (
    "Công ty Alpha báo lãi quý 3 tăng 20%. Alpha ký hợp đồng với Beta trị giá 10 tỷ đồng. "
    "Beta khai trương nhà máy mới tại Bình Dương. Chính phủ ban hành nghị định mới về thuế."
)
ART = Article("a1", "src", "Alpha và Beta", TEXT, None)


def _pred(events):
    rows = [{"chunk_index": 0, "chunk_start": 0, "chunk_end": len(TEXT), "raw_text": json.dumps({"events": events})}]
    return postprocess_b0(ART, rows)


def _ev(t, parts, ev):
    return {"event_type": t, "participants": parts, "evidence": ev}


def test_bx01_filter_reasons_and_union():
    b06 = _pred([_ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi quý 3 tăng 20%"])])
    b03 = _pred(
        [
            _ev("other", ["Alpha"], ["báo lãi quý 3 tăng 20%"]),  # duplicate of B06 (any type)
            _ev("business_deal", ["Alpha", "Beta"], ["Alpha ký hợp đồng với Beta"]),  # to verifier
            _ev("business_deal", ["Alpha"], ["Alpha ký hợp đồng với Beta trị giá 10 tỷ"]),  # dup of candidate
            _ev("legal_regulatory", [], ["chính phủ ban hành nghị định mới"]),  # casefold only
        ]
    )
    recs = extension.bx01_candidates(ART, b06, b03)
    assert [r["reason"] for r in recs] == [
        "duplicate_of_b06",
        "new_grounded_candidate",
        "duplicate_of_candidate",
        "evidence_not_verbatim",
    ]
    assert recs[0]["duplicate_type_differs"] is True
    recs[1]["decision"] = "added"
    out = extension.union_predictions({"a1": b06}, {"a1": b03}, recs, lambda c: c["decision"] == "added", "bx01")
    assert out[0]["events"][0] == b06["events"][0] and len(out[0]["events"]) == 2
    assert out[0]["bx01"] == {"b06_events": 1, "added": 1}
    assert b06["events"] and len(b06["events"]) == 1  # inputs unchanged


def test_verdict_parsing_and_schema():
    assert extension.parse_verdict('{"reason": "ok", "decision": "ACCEPT"}') == ("ACCEPT", "ok")
    assert extension.parse_verdict('{"reason": "x", "decision": "MAYBE"}')[0] is None
    assert extension.parse_verdict("not json")[0] is None
    assert extension.VERIFY_SCHEMA["properties"]["decision"]["enum"] == ["ACCEPT", "REJECT"]


def test_verifier_prompt_has_guideline_article_events_candidate(tmp_path):
    from se363_experiment_a.data import repo_root

    from se363_experiment_b.extension_run import guideline_text, verifier_system

    root = repo_root()
    cfg = config_mod.load("BX01", "full")
    system = verifier_system(root, cfg)
    assert guideline_text() in system and "4.1 Event types" in system
    tmpl = (root / "experiments/experiment_b" / cfg["method"]["verifier_user"]).read_text(encoding="utf-8")
    user = extension.verifier_user(
        ART, [_ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi"])], _ev("other", [], ["x"]), tmpl
    )
    assert TEXT in user and "[1] event_type: earnings" in user and 'evidence: "x"' in user


def test_type_definitions_are_guideline_rows():
    defs = bx02.type_definitions()
    assert set(defs) == set(extension.TYPES)
    text = B01_PROMPT.read_text(encoding="utf-8")
    for t, d in defs.items():
        assert f"| {t} | {d['include']} | {d['distinction']} |" in text


def test_negative_sampling_is_deterministic_and_order_free():
    a = [extension.negative_pick(f"x{i}", t, 2, 0.1) for i in range(400) for t in extension.TYPES]
    b = [extension.negative_pick(f"x{i}", t, 2, 0.1) for i in range(400) for t in extension.TYPES]
    assert a == b and 0.05 < sum(a) / len(a) < 0.15
    assert not any(extension.negative_pick("x", "other", 2, 0.0) for _ in range(3))
    assert extension.negative_pick("x", "other", 2, 1.0)


def test_merge_typed_rules():
    per_type = {
        "earnings": [_ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi quý 3 tăng 20%"])],
        "business_deal": [
            _ev("business_deal", ["Alpha", "Beta"], ["Alpha ký hợp đồng với Beta"]),
            _ev("business_deal", ["Alpha"], ["Alpha ký hợp đồng với Beta trị giá 10 tỷ"]),  # same-type duplicate
        ],
        "other": [
            _ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi quý 3 tăng 20%"]),  # mismatch + same-type dup
            _ev("other", [], ["Alpha ký hợp đồng với Beta"]),
        ],  # cross-type near duplicate: kept
    }
    events, log = extension.merge_typed(ART, per_type)
    fates = [(r["prompt_type"], r["fate"], r["type_mismatch"]) for r in log]
    assert fates == [
        ("earnings", "kept", False),
        ("business_deal", "kept", False),
        ("business_deal", "duplicate_dropped", False),
        ("other", "duplicate_dropped", True),
        ("other", "kept", False),
    ]
    assert [e["event_type"] for e in events] == ["earnings", "business_deal", "other"]
    assert "cross_type_near_duplicate_of" in log[-1]


def test_type_examples_targets_and_negatives(ds, qwen_count):
    count = qwen_count[0]
    from se363_experiment_a.data import repo_root

    from se363_experiment_b.runner import b0_plans

    root = repo_root()
    ids = ds.ids("train")[:6]
    plans = b0_plans(root, [ds.articles[a] for a in ids], count)
    tok = lambda s: list(range(len(s) // 4 + 1))  # noqa: E731 - lengths only
    tmpl = bx02.load_template()
    ex, rep = bx02.type_examples(ds, ids, plans, B01_PROMPT.read_text(encoding="utf-8"), tok, 10**6, 1.0, 2, tmpl)
    assert rep["examples"] == rep["positive_pairs"] + rep["negative_pairs_kept"]
    assert rep["negative_pairs_kept"] == rep["negative_pairs_total"]
    assert rep["examples"] == 6 * sum(len(plans[a].chunks) for a in ids)
    ex0, rep0 = bx02.type_examples(ds, ids, plans, B01_PROMPT.read_text(encoding="utf-8"), tok, 10**6, 0.0, 2, tmpl)
    assert rep0["negative_pairs_kept"] == 0 and all(e["positive"] for e in ex0)
    n_events = sum(len(ds.references[a].events) for a in ids)
    assert sum(v["events"] for v in rep0["per_type"].values()) >= n_events  # events split over chunks count twice


def test_extension_configs():
    for eid in ("BX01", "BX02"):
        cfg = config_mod.load(eid, "full")
        assert cfg["experiment"]["post_hoc"] and cfg["experiment"]["extension"]
        assert cfg["data"]["eval_splits"] == ["dev"]
    b = config_mod.load("BX02", "full")
    assert b["training"]["seed"] == 2 and b["training"]["epochs"] == 2 and b["method"]["negative_rate"] == 0.10
    assert "__inner/adapter" in b["method"]["init_adapter"]
