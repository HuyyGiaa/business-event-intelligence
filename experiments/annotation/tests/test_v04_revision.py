import json

import pytest

from annotation_tools.v04_revision import RevisionError, apply_operations, revise, target_sha256

TEXT = "FPT ký hợp đồng với NEC. GDP tăng 8%."
A, B = "a" * 64, "b" * 64


def _record(aid):
    return {"article_id": aid,
            "entities": [{"field": "clean_content", "start": 0, "end": 3, "text": "FPT", "label": "COMPANY"},
                         {"field": "clean_content", "start": 20, "end": 23, "text": "NEC", "label": "COMPANY"}],
            "events": [{"event_type": "business_deal", "participants": ["FPT", "NEC"],
                        "evidence": ["FPT ký hợp đồng với NEC."]},
                       {"event_type": "other", "participants": [], "evidence": ["GDP tăng 8%."]}]}


def _setup(tmp_path):
    snap = tmp_path / "data/phase3/dataset"
    snap.mkdir(parents=True)
    rows = [{"article_id": i, "source": "s", "title": "T", "clean_content": TEXT, "content_hash": "h",
             "article_version": 1} for i in (A, B)]
    (snap / "articles.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    base = tmp_path / "base"
    base.mkdir()
    recs = [_record(i) for i in (A, B)]
    (base / "annotations.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs),
                                            encoding="utf-8")
    (base / "record_manifest.jsonl").write_text("".join(
        json.dumps({"article_id": r["article_id"], "content_hash": "h", "annotation_run_id": "run",
                    "target_sha256": target_sha256(r)}) + "\n" for r in recs), encoding="utf-8")
    return base


def _spec(tmp_path, ops):
    path = tmp_path / "corrections.json"
    path.write_text(json.dumps({"revision_id": "rev1", "revised_at": "2026-12-21T00:00:00Z",
                                "effective_guideline_version": "g+add1", "effective_prompt_version": "p+add1",
                                "addendum_sha256": "x", "corrections": [{"article_id": B, "ops": ops}]}),
                    encoding="utf-8")
    return path


def _op(kind, **kw):
    return {"op": kind, "category": "c", "reason": "r", "guideline": "A1", **kw}


def test_unchanged_records_stay_byte_identical_and_changed_get_provenance(tmp_path):
    base = _setup(tmp_path)
    report = revise(base, _spec(tmp_path, [_op("remove_event", event=1)]), tmp_path / "out", tmp_path)
    assert report["passed"] and report["records_changed"] == 1
    old = (base / "annotations.jsonl").read_text().splitlines()
    new = (tmp_path / "out/annotations.jsonl").read_text().splitlines()
    assert new[0] == old[0] and new[1] != old[1]
    assert (base / "record_manifest.jsonl").read_text().splitlines()[0] == \
        (tmp_path / "out/record_manifest.jsonl").read_text().splitlines()[0]
    entry = json.loads((tmp_path / "out/record_manifest.jsonl").read_text().splitlines()[1])
    assert entry["annotation_run_id"] == "run"
    assert entry["revision"]["previous_target_sha256"] == target_sha256(_record(B))
    assert entry["target_sha256"] == target_sha256(json.loads(new[1]))
    diff = json.loads((tmp_path / "out/revision_diff.jsonl").read_text())
    assert diff["original"] == _record(B) and len(diff["revised"]["events"]) == 1


def test_operations_use_original_indices():
    rec = _record(A)
    out = apply_operations(rec, [_op("set_participants", event=0, participants=["FPT"]),
                                 _op("remove_event", event=1)])
    assert out["events"] == [{"event_type": "business_deal", "participants": ["FPT"],
                              "evidence": ["FPT ký hợp đồng với NEC."]}]
    merged = apply_operations(rec, [_op("merge_events", events=[0, 1])])
    assert len(merged["events"]) == 1 and merged["events"][0]["evidence"][-1] == "GDP tăng 8%."
    assert rec == _record(A)
    with pytest.raises(RevisionError):
        apply_operations(rec, [_op("remove_event", event=1), _op("set_event_type", event=1, event_type="other")])
    with pytest.raises(RevisionError):
        apply_operations(rec, [{"op": "remove_event", "event": 0}])


def test_invalid_revision_writes_nothing(tmp_path):
    base = _setup(tmp_path)
    bad = _spec(tmp_path, [_op("set_participants", event=0, participants=["GDP"])])
    with pytest.raises(SystemExit, match="not a COMPANY"):
        revise(base, bad, tmp_path / "out", tmp_path)
    assert not (tmp_path / "out").exists()
