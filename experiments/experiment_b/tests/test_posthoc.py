"""B08/B09 post-hoc experiments: recovery merge rules and the chunk-merge log on synthetic articles."""

import json

from se363_baseline.runner import postprocess_b0
from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.contracts import Article

from se363_experiment_b import config as config_mod
from se363_experiment_b.posthoc import chunk_merge_log, event_listing, recovery_merge, recovery_user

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


def test_recovery_keeps_pass1_and_filters_candidates():
    p1 = _pred([_ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi quý 3 tăng 20%"])])
    p2 = _pred(
        [
            _ev("business_deal", ["Alpha"], ["báo lãi quý 3 tăng 20%"]),  # same evidence, other type -> duplicate
            _ev("business_deal", ["Alpha", "Beta"], ["Alpha ký hợp đồng với Beta"]),  # new, verbatim -> added
            _ev("business_deal", ["Alpha", "Beta"], ["Alpha ký hợp đồng với Beta trị giá 10 tỷ"]),  # dup of added
            _ev("product_operations", ["Beta"], ["Beta mở nhà máy ở Bình Dương"]),  # paraphrase -> rejected
            _ev("legal_regulatory", [], ["chính phủ ban hành nghị định mới"]),  # casefold only -> rejected
        ]
    )
    merged, log = recovery_merge(ART, p1, p2, ("exact", "normalized"), 0.5)
    assert merged["events"][0] == p1["events"][0]
    assert [r["reason"] for r in log] == [
        "duplicate_of_pass1",
        "new_grounded_event",
        "duplicate_of_added",
        "evidence_not_verbatim",
        "evidence_not_verbatim",
    ]
    assert log[0]["duplicate_type_differs"] is True
    assert len(merged["events"]) == 2 and merged["b09"]["added"] == 1


def test_recovery_prompt_lists_pass1_events():
    p1 = _pred([_ev("earnings", ["Alpha"], ["Công ty Alpha báo lãi quý 3 tăng 20%"])])
    text = recovery_user(ART, TextChunk(0, 0, len(TEXT)), 1, p1["events"], "LIST:\n{events}")
    assert text.endswith(
        '[1] event_type: earnings; participants: Alpha; evidence: "Công ty Alpha báo lãi quý 3 tăng 20%"'
    )
    assert TEXT in text and event_listing([]) == "(none)"


def test_chunk_merge_log_records_every_event():
    cut = TEXT.index("Beta khai")
    rows = [
        {
            "chunk_index": 0,
            "chunk_start": 0,
            "chunk_end": cut + 10,
            "raw_text": json.dumps(
                {"events": [_ev("business_deal", ["Alpha", "Beta"], ["Alpha ký hợp đồng với Beta"])]}
            ),
        },
        {
            "chunk_index": 1,
            "chunk_start": cut - 40,
            "chunk_end": len(TEXT),
            "raw_text": json.dumps(
                {
                    "events": [
                        _ev("business_deal", ["Alpha", "Beta"], ["hợp đồng với Beta trị giá 10 tỷ đồng"]),  # folded
                        _ev("business_deal", ["Beta"], ["Beta trị giá 10 tỷ đồng"]),  # other participants: kept
                        _ev("product_operations", ["Beta"], ["Beta khai trương nhà máy mới"]),
                    ]
                }
            ),
        },
    ]
    pred = postprocess_b0(ART, rows)
    log = chunk_merge_log(ART, rows, pred)
    fates = [r["fate"] for r in log]
    assert fates == ["kept_near_duplicate", "folded", "kept_near_duplicate", "kept"]  # 1st and 3rd overlap
    assert len(pred["events"]) == 3 and pred["cross_chunk_merged"] == 1


def test_posthoc_configs_load():
    for eid, variant in (("B08", "chunked"), ("B09", "recovery")):
        cfg = config_mod.load(eid, "full")
        assert cfg["method"]["variant"] == variant and cfg["experiment"]["post_hoc"] is True
        assert cfg["inference"]["seed"] == config_mod.SAMPLING_SEED
    assert config_mod.load("B08", "full")["method"]["chunking"] == {"max_text_tokens": 1024, "overlap_tokens": 200}
