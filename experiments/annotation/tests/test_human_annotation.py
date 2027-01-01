"""Tests of the human annotation tool (guideline v0.5-draft.2): spans, validation, store, export, packaging.

Only synthetic articles from human_annotation.examples are used.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from annotation_tools import spans
from human_annotation import examples, package, sampling
from human_annotation.store import Store, StoreError
from human_annotation.validation import (
    _argument_validator,
    argument_record,
    core_event_sha256,
    empty_arguments,
    outside_event_evidence,
    to_core,
    validate_work,
)

ROWS = examples.build_articles()
BY_KEY = {a["key"]: r for a, r in zip(examples.ARTICLES, ROWS, strict=True)}
EXAMPLES = {ex["core"]["article_id"]: ex for ex in examples.build_examples(ROWS)}
GUIDELINE = Path(__file__).resolve().parents[1] / "guidelines" / "ANNOTATION_GUIDELINES_v0.5_vi.md"


def work_from_example(key: str) -> dict:
    """A complete work record built from a synthetic example (what an annotator would have saved)."""

    art = BY_KEY[key]
    ex = copy.deepcopy(EXAMPLES[art["article_id"]])
    entities = [{"uid": f"e{k}", **e} for k, e in enumerate(ex["core"]["entities"])]
    events = []
    for k, ev in enumerate(ex["core"]["events"]):
        evidence = [spans.resolve(art, "clean_content", t) for t in ev["evidence"]]
        uid = next((a["event_uid"] for a in ex["arguments"] if a["event_index"] == k), f"ev_{k:012x}")
        events.append(
            {
                "uid": uid,
                "event_type": ev["event_type"],
                "participants": ev["participants"],
                "evidence": evidence,
            }
        )
    arguments = {
        a["event_uid"]: {"event_type": a["event_type"], "values": a["arguments"], "flags": []}
        for a in ex["arguments"]
    }
    return {
        "article_id": art["article_id"],
        "entities": entities,
        "events": events,
        "arguments": arguments,
        "flags": [],
        "read_to_end": True,
        "no_entities_confirmed": not entities,
        "no_events_confirmed": not events,
        "warnings_acknowledged": None,
    }


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "datasets").mkdir()
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ROWS)
    for name in ("pilot", "main"):
        (tmp_path / "datasets" / f"{name}_articles.jsonl").write_text(lines, encoding="utf-8")
    (tmp_path / "datasets" / "dataset_manifest.json").write_text(
        '{"dataset_version": "test"}', encoding="utf-8"
    )
    (tmp_path / "ANNOTATION_GUIDELINES_v0.5_vi.md").write_text("# test\n", encoding="utf-8")
    return tmp_path


def save(store: Store, dataset: str, work: dict) -> dict:
    current = store.load("annotator_a", dataset, work["article_id"])
    return store.save("annotator_a", dataset, work["article_id"], {**work, "revision": current["revision"]})


# ---- offsets and Unicode ----


def test_unicode_offsets_are_code_points() -> None:
    art = BY_KEY["synthetic-unicode"]
    title = art["title"]
    assert "à" in title and "😀" in title  # combining grave accent and an astral emoji
    span = spans.resolve(art, "title", "😀")
    assert title[span["start"] : span["end"]] == "😀" and span["end"] - span["start"] == 1
    after = spans.resolve(
        art, "clean_content", "Omega", 2
    )  # repeated mention after an emoji and a blank line
    assert art["clean_content"][after["start"] : after["end"]] == "Omega"
    assert "\n\n" in art["clean_content"][: after["start"]]


def test_span_cutting_a_combining_mark_is_flagged() -> None:
    art = BY_KEY["synthetic-unicode"]
    i = art["clean_content"].index("Hoà")
    work = {
        "article_id": art["article_id"],
        "entities": [
            {"field": "clean_content", "start": i, "end": i + 3, "text": "Hoa", "label": "LOCATION"}
        ],
        "events": [],
    }
    result = validate_work(work, art)
    assert any("combining" in w for w in result["warnings"])


def test_overlap_and_duplicate_entities_are_errors() -> None:
    art = BY_KEY["synthetic-earnings"]
    a = spans.resolve(art, "clean_content", "Công ty Cổ phần Alpha")
    b = spans.resolve(art, "clean_content", "Cổ phần Alpha")
    work = {
        "article_id": art["article_id"],
        "events": [],
        "entities": [{**a, "label": "COMPANY"}, {**b, "label": "PERSON"}, {**a, "label": "COMPANY"}],
    }
    errors = validate_work(work, art)["errors"]
    assert errors and validate_work(work, art)["completion_blockers"]


# ---- arguments ----


def test_synthetic_examples_are_valid() -> None:
    for key in ("synthetic-earnings", "synthetic-deal", "synthetic-zero-event"):
        result = validate_work(work_from_example(key), BY_KEY[key])
        assert result["errors"] == [] and result["completion_blockers"] == [], (key, result)


def test_unreviewed_arguments_block_completion() -> None:
    work = work_from_example("synthetic-deal")
    work["arguments"].pop(work["events"][2]["uid"])  # third deal: no argument entry yet
    result = validate_work(work, BY_KEY["synthetic-deal"])
    assert result["errors"] == []
    assert any("sự kiện 3" in b and "chưa xem xét" in b for b in result["completion_blockers"])
    values = work["arguments"][work["events"][0]["uid"]]["values"]
    values["parties"]["items"][0]["role"] = "unreviewed"
    result = validate_work(work, BY_KEY["synthetic-deal"])
    assert any("sự kiện 1" in b for b in result["completion_blockers"])


def test_value_must_equal_span_text() -> None:
    work = work_from_example("synthetic-deal")
    slot = work["arguments"][work["events"][0]["uid"]]["values"]["deal_value"]
    slot["value"] = "100 tỷ"
    assert any(
        "differs from its span text" in e for e in validate_work(work, BY_KEY["synthetic-deal"])["errors"]
    )


def test_date_rules() -> None:
    art = BY_KEY["synthetic-deal"]
    work = work_from_example("synthetic-deal")
    values = work["arguments"][work["events"][0]["uid"]]["values"]
    values["time_expression"] = {"status": "not_stated", "value": None, "evidence": []}
    assert any("needs a filled time_expression" in e for e in validate_work(work, art)["errors"])
    work = work_from_example("synthetic-deal")
    work["arguments"][work["events"][0]["uid"]]["values"]["event_date"]["value"] = "2026-02-30"
    assert any("not a valid ISO date" in e for e in validate_work(work, art)["errors"])
    work = work_from_example("synthetic-deal")
    work["arguments"][work["events"][0]["uid"]]["values"]["event_date"]["basis"] = None
    assert validate_work(work, art)["errors"]


def test_not_stated_cannot_carry_evidence_and_required_names() -> None:
    art = BY_KEY["synthetic-earnings"]
    work = work_from_example("synthetic-earnings")
    values = work["arguments"][work["events"][0]["uid"]]["values"]
    values["company"]["status"] = "not_stated"
    assert validate_work(work, art)["errors"]
    work = work_from_example("synthetic-earnings")
    values = work["arguments"][work["events"][0]["uid"]]["values"]
    values["metrics"]["items"][0]["metric"] = {"status": "not_stated", "value": None, "evidence": []}
    assert any("metric name is required" in e for e in validate_work(work, art)["errors"])


def test_role_enum_and_flags() -> None:
    art = BY_KEY["synthetic-deal"]
    work = work_from_example("synthetic-deal")
    work["arguments"][work["events"][0]["uid"]]["values"]["parties"]["items"][0]["role"] = "buyer"
    assert validate_work(work, art)["errors"]
    work = work_from_example("synthetic-deal")
    work["arguments"][work["events"][0]["uid"]]["flags"] = ["ARG_OUTSIDE_EVIDENCE"]  # removed in draft.2
    assert validate_work(work, art)["errors"]


def test_outside_event_evidence_is_computed() -> None:
    work = work_from_example("synthetic-earnings")
    event = work["events"][0]
    paths = outside_event_evidence(work["arguments"][event["uid"]]["values"], event)
    assert "reporting_period" in paths  # taken from the title
    assert "company" not in paths  # inside the first evidence sentence


def test_argument_record_links_to_core_event() -> None:
    work = work_from_example("synthetic-deal")
    core = to_core(work)
    for index, event in enumerate(work["events"]):
        record = argument_record(work, index, event, core["events"][index])
        assert record["event_uid"] == event["uid"]
        assert record["core_event_sha256"] == core_event_sha256(core["events"][index])
        assert list(_argument_validator().iter_errors(record)) == []
    blank = argument_record(
        {"article_id": "a" * 64, "arguments": {}},
        0,
        {"uid": "ev_000000000001", "event_type": "earnings"},
        {"event_type": "earnings"},
    )
    assert blank["arguments"] == empty_arguments("earnings")


# ---- store ----


def test_annotator_lock_and_pilot_main_separation(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    with pytest.raises(StoreError) as err:
        store.set_annotator("annotator_b")
    assert err.value.status == 409
    work = work_from_example("synthetic-earnings")
    save(store, "pilot", work)
    assert store.work_path("annotator_a", "pilot", work["article_id"]).exists()
    assert not store.work_path("annotator_a", "main", work["article_id"]).exists()
    assert store.load("annotator_a", "main", work["article_id"])["entities"] == []
    with pytest.raises(StoreError):
        store.load("annotator_b", "pilot", work["article_id"])


def test_revision_conflict_and_atomic_restore(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    work = work_from_example("synthetic-deal")
    saved = save(store, "pilot", work)
    with pytest.raises(StoreError) as err:
        store.save("annotator_a", "pilot", work["article_id"], {**work, "revision": saved["revision"] - 1})
    assert err.value.status == 409
    again = Store(root).load("annotator_a", "pilot", work["article_id"])
    assert again["revision"] == saved["revision"] and len(again["events"]) == 3
    assert not list(store.work_dir("annotator_a", "pilot").rglob("*.tmp"))


def test_deleting_an_event_keeps_other_argument_links(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    work = work_from_example("synthetic-deal")
    save(store, "pilot", work)
    kept = work["events"][1]["uid"]
    entry = copy.deepcopy(work["arguments"][kept])
    work = store.load("annotator_a", "pilot", work["article_id"])
    work["events"].pop(0)
    saved = save(store, "pilot", work)
    assert [e["uid"] for e in saved["events"]][0] == kept
    assert saved["arguments"][kept] == entry
    assert len(saved["arguments"]) == 2  # the deleted event's argument is pruned


def test_changing_event_type_drops_stale_arguments(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    work = work_from_example("synthetic-deal")
    work["events"][0]["event_type"] = "product_operations"
    saved = save(store, "pilot", work)
    assert work["events"][0]["uid"] not in saved["arguments"]


def test_legacy_event_ids_are_normalised_stably(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    work = work_from_example("synthetic-earnings")
    legacy = "c29d44ec0c0c46e1b7952dcdf9c396b1"
    old = work["events"][0]["uid"]
    work["events"][0]["uid"] = legacy
    work["arguments"] = {legacy: work["arguments"][old]}
    path = store.work_path("annotator_a", "pilot", work["article_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({**store.blank("annotator_a", "pilot", BY_KEY["synthetic-earnings"]), **work}),
        encoding="utf-8",
    )
    first = store.load("annotator_a", "pilot", work["article_id"])
    second = store.load("annotator_a", "pilot", work["article_id"])
    uid = first["events"][0]["uid"]
    assert uid.startswith("ev_") and uid == second["events"][0]["uid"] and uid in first["arguments"]


def test_completion_and_export(root: Path) -> None:
    store = Store(root)
    store.set_annotator("annotator_a")
    for key in ("synthetic-earnings", "synthetic-deal", "synthetic-zero-event"):
        work = work_from_example(key)
        save(store, "pilot", work)
        store.set_status("annotator_a", "pilot", work["article_id"], "completed")
    incomplete = work_from_example("synthetic-earnings")
    incomplete["arguments"] = {}
    save(store, "main", incomplete)
    with pytest.raises(StoreError):
        store.set_status("annotator_a", "main", incomplete["article_id"], "completed")

    result = store.export("annotator_a", "pilot")
    out = Path(result["path"])
    names = {p.name for p in out.iterdir()}
    assert {
        "annotations.jsonl",
        "argument_annotations.jsonl",
        "annotation_manifest.jsonl",
        "annotation_progress.json",
        "review_notes.jsonl",
        "validation_report.json",
        "SHA256SUMS",
    } <= names
    for line in (out / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    manifest = {
        json.loads(x)["article_id"]: json.loads(x)
        for x in (out / "annotation_manifest.jsonl").read_text().splitlines()
    }
    cores = {
        json.loads(x)["article_id"]: json.loads(x)
        for x in (out / "annotations.jsonl").read_text().splitlines()
    }
    args = [json.loads(x) for x in (out / "argument_annotations.jsonl").read_text().splitlines()]
    assert len(args) == 4  # 1 earnings + 3 deals; the zero-event article has none
    for record in args:
        m = manifest[record["article_id"]]
        assert m["event_uids"][record["event_index"]] == record["event_uid"]
        assert record["core_event_sha256"] == core_event_sha256(
            cores[record["article_id"]]["events"][record["event_index"]]
        )
        assert list(_argument_validator().iter_errors(record)) == []
    assert all(
        m["label_source"] == "human_independent" and m["status"] == "completed" for m in manifest.values()
    )
    assert all(set(c) == {"article_id", "entities", "events"} for c in cores.values())  # closed core v0.4


# ---- no label leakage into packages ----


def test_dataset_check_rejects_labels(tmp_path: Path) -> None:
    good = tmp_path / "ok.jsonl"
    good.write_text(json.dumps({k: ROWS[0].get(k) for k in sampling.ARTICLE_FIELDS}) + "\n", encoding="utf-8")
    assert package.check_dataset(good) == 1
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({**ROWS[0], "events": []}) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        package.check_dataset(bad)


def test_guideline_is_draft_and_has_no_evidence_only_rule() -> None:
    text = GUIDELINE.read_text(encoding="utf-8")
    assert "DRAFT — Pending Human Pilot" in text and "v0.5-draft.2" in text
    assert "bị bãi bỏ" in text  # evidence-only protocol explicitly withdrawn
    assert "argument-annotation-v0.5-draft.2" in text
