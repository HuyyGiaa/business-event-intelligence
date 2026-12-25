"""Synthetic tests for the v0.4-pilot target (4-label Business NER + simplified events).

All article texts are invented; nothing comes from the corpus.
"""

from __future__ import annotations

import copy
import hashlib
from datetime import UTC, datetime

from annotation_tools import v04

TITLE = "Alpha ký hợp đồng 50 triệu USD với Beta"
CONTENT = ("Ông Nguyễn Văn An, Chủ tịch Công ty CP Alpha, cho biết công ty đã ký hợp đồng 50 triệu USD với Beta "
           "tại TP.HCM. Alpha cũng đặt kế hoạch lợi nhuận 1.000 tỷ đồng, tăng 5%.")
ART = {"article_id": "a" * 64, "article_version": 1, "content_hash": "b" * 64, "source": "test",
       "title": TITLE, "clean_content": CONTENT}
RUN = {"annotation_run_id": "test-v04", "annotator_id": "test", "model_id": "test", "guideline_version": v04.V04,
       "prompt_version": "p", "prompt_sha256": "c" * 64, "guideline_sha256": "d" * 64}
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def ent(q, label, field="clean_content", occ=None):
    d = {"field": field, "quote": q, "label": label}
    if occ:
        d["occurrence"] = occ
    return d


def draft():
    return {"article_id": ART["article_id"], "review_flags": [],
            "entities": [ent("Alpha", "COMPANY", "title"), ent("50 triệu USD", "MONEY", "title"),
                         ent("Beta", "COMPANY", "title"), ent("Nguyễn Văn An", "PERSON"),
                         ent("Công ty CP Alpha", "COMPANY"), ent("50 triệu USD", "MONEY"), ent("Beta", "COMPANY"),
                         ent("TP.HCM", "LOCATION"), ent("Alpha", "COMPANY", occ=2), ent("1.000 tỷ đồng", "MONEY")],
            "events": [{"event_type": "business_deal", "participants": ["Công ty CP Alpha", "Beta"],
                        "evidence": ["công ty đã ký hợp đồng 50 triệu USD với Beta tại TP.HCM"]},
                       {"event_type": "earnings", "participants": ["Alpha"],
                        "evidence": ["Alpha cũng đặt kế hoạch lợi nhuận 1.000 tỷ đồng"]}]}


def built():
    target, manifest, outcome = v04.build_record(draft(), ART, RUN, now=NOW)
    assert outcome["errors"] == [], outcome["errors"]
    return target, manifest


def test_valid_record_builds_with_offsets_and_separate_manifest():
    target, manifest = built()
    assert set(target) == {"article_id", "entities", "events"}
    for e in target["entities"]:
        assert ART[e["field"]][e["start"]:e["end"]] == e["text"]
        assert set(e) == {"field", "start", "end", "text", "label"}
    assert all(set(ev) == {"event_type", "participants", "evidence"} for ev in target["events"])
    assert manifest["content_hash"] == ART["content_hash"] and "review_flags" in manifest
    assert "review_flags" not in target and "metadata" not in target


def test_empty_arrays_are_valid():
    errors, _ = v04.validate_record({"article_id": ART["article_id"], "entities": [], "events": []}, ART)
    assert errors == []


def test_unknown_label_and_event_type_rejected():
    target, _ = built()
    bad = copy.deepcopy(target)
    bad["entities"][0]["label"] = "ORG"
    bad["events"][0]["event_type"] = "merger"
    errors, _ = v04.validate_record(bad, ART)
    assert any("label" in e for e in errors) and any("event_type" in e for e in errors)


def test_removed_fields_rejected():
    target, _ = built()
    for field, where in (("status", "event"), ("event_id", "event"), ("role", "event"), ("company_id", "entity"),
                         ("mention_id", "entity"), ("primary_event_id", "root"), ("metadata", "root")):
        bad = copy.deepcopy(target)
        holder = bad if where == "root" else bad["events"][0] if where == "event" else bad["entities"][0]
        holder[field] = "x"
        errors, _ = v04.validate_record(bad, ART)
        assert any(f"removed field present" in e and field in e for e in errors), field


def test_offsets_and_text_mismatch_rejected():
    target, _ = built()
    bad = copy.deepcopy(target)
    bad["entities"][0]["end"] += 1
    assert any("text mismatch" in e for e in v04.validate_record(bad, ART)[0])
    bad = copy.deepcopy(target)
    bad["entities"][0]["end"] = 10_000
    assert any("out of range" in e for e in v04.validate_record(bad, ART)[0])


def test_duplicate_and_overlapping_spans_rejected():
    target, _ = built()
    dup = copy.deepcopy(target)
    dup["entities"].append(copy.deepcopy(dup["entities"][0]))
    assert any("duplicate span" in e for e in v04.validate_record(dup, ART)[0])
    over = copy.deepcopy(target)
    start = CONTENT.index("Công ty CP Alpha")
    over["entities"].append({"field": "clean_content", "start": start + 11, "end": start + 16, "text": "Alpha",
                             "label": "COMPANY"})
    assert any("overlaps" in e for e in v04.validate_record(over, ART)[0])


def test_participant_must_be_company_mention_text():
    target, _ = built()
    bad = copy.deepcopy(target)
    bad["events"][0]["participants"] = ["Alpha Group"]
    assert any("not a COMPANY mention" in e for e in v04.validate_record(bad, ART)[0])
    bad["events"][0]["participants"] = ["Nguyễn Văn An"]
    assert any("annotated as PERSON" in e for e in v04.validate_record(bad, ART)[0])
    bad["events"][0]["participants"] = ["Beta", "Beta"]
    assert any("non-unique" in e or "unique" in e for e in v04.validate_record(bad, ART)[0])


def test_empty_participants_allowed_but_evidence_required_and_verbatim():
    target, _ = built()
    ok = copy.deepcopy(target)
    ok["events"][0]["participants"] = []
    assert v04.validate_record(ok, ART)[0] == []
    bad = copy.deepcopy(target)
    bad["events"][0]["evidence"] = []
    assert v04.validate_record(bad, ART)[0]
    bad["events"][0]["evidence"] = ["Alpha ký hợp đồng lớn"]  # paraphrase
    assert any("not found verbatim" in e for e in v04.validate_record(bad, ART)[0])


def test_duplicate_event_rejected():
    target, _ = built()
    bad = copy.deepcopy(target)
    bad["events"].append(copy.deepcopy(bad["events"][0]))
    assert any("duplicate event" in e for e in v04.validate_record(bad, ART)[0])


def test_repeated_quote_requires_occurrence():
    d = draft()
    d["entities"].append(ent("Beta", "COMPANY", "clean_content"))
    d["entities"] = [e for e in d["entities"] if not (e["quote"] == "Alpha" and e.get("occurrence") == 2)]
    d["entities"].append(ent("Alpha", "COMPANY"))  # occurs twice in content -> occurrence required
    target, _, outcome = v04.build_record(d, ART, RUN, now=NOW)
    assert target is None and any("occurrence required" in e for e in outcome["errors"])


def test_heuristic_warnings_for_honorific_percentage_and_unlabelled_occurrence():
    d = draft()
    d["entities"] = [e for e in d["entities"] if not (e["quote"] == "Alpha" and e.get("occurrence") == 2)]
    d["entities"] = [e for e in d["entities"] if e["quote"] != "Nguyễn Văn An"] + [ent("Ông Nguyễn Văn An", "PERSON")]
    d["entities"].append(ent("5%", "MONEY"))
    d["events"][1]["participants"] = []
    _, _, outcome = v04.build_record(d, ART, RUN, now=NOW)
    assert outcome["errors"] == []
    text = " | ".join(outcome["warnings"])
    assert "honorific" in text and "percentage" in text and "unlabelled occurrence of COMPANY 'Alpha'" in text


def test_dataset_checks_ids_hashes_and_preserved_artifacts(tmp_path):
    target, manifest = built()
    articles = {ART["article_id"]: ART}
    keep = tmp_path / "keep.txt"
    keep.write_text("frozen", encoding="utf-8")
    preserved = {"keep.txt": hashlib.sha256(b"frozen").hexdigest()}
    ok = v04.validate_dataset([target], [manifest], [ART["article_id"]], articles, preserved, tmp_path)
    assert ok["passed"], ok
    bad_manifest = dict(manifest, content_hash="e" * 64)
    report = v04.validate_dataset([target, target], [bad_manifest], [ART["article_id"], "f" * 64], articles)
    assert report["duplicate_ids"] and report["missing_ids"] and report["manifest_problems"] and not report["passed"]
    keep.write_text("changed", encoding="utf-8")
    changed = v04.validate_dataset([target], [manifest], [ART["article_id"]], articles, preserved, tmp_path)
    assert changed["preserved_artifact_problems"] and not changed["passed"]
    unexpected = v04.validate_dataset([target], [manifest], [], articles)
    assert unexpected["unexpected_ids"] == [ART["article_id"]]
