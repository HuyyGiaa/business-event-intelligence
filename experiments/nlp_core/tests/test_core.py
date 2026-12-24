"""Unit tests for se363_nlp_core with synthetic Vietnamese fixtures (no model, no network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from se363_nlp_core.alignment import EntityCandidate, align_entities, find_occurrences, merge_mentions
from se363_nlp_core.chunking import ChunkingError, TextChunk, assert_full_coverage, plan_chunks
from se363_nlp_core.contracts import Article, ArticleAnnotation, ContractError, EntityMention, Event
from se363_nlp_core.evidence import dedupe_events, ground_excerpt, ground_excerpt_all
from se363_nlp_core.integrity import DatasetExpectations, check_dataset
from se363_nlp_core.io import load_annotations, load_articles, sha256_file, write_jsonl
from se363_nlp_core.parsing import ParseError, extract_json_object, parse_entities, parse_events

TITLE = "Vinamilk ký hợp đồng 50 triệu USD tại Việt Nam"
CONTENT = "Ông Nguyễn Văn Nam cho biết Vinamilk mở nhà máy ở Namibia.\nVinamilk và FPT hợp tác tại Hà Nội."


def article(article_id: str = "a1", source: str = "s1", content: str = CONTENT) -> Article:
    return Article(article_id, source, TITLE, content, "2026-12-01 00:00:00")


# --- contracts / io / integrity -------------------------------------------------------------


def test_entity_check_and_roundtrip() -> None:
    mention = EntityMention("title", 0, 8, "COMPANY", "Vinamilk")
    assert mention.check(article()) is None
    assert EntityMention.from_dict(mention.to_dict()) == mention
    assert EntityMention("title", 0, 7, "COMPANY", "Vinamilk").check(article()) is not None
    assert EntityMention("title", 0, 8, "ORG", "Vinamilk").check(article()) is not None


def test_load_rejects_duplicate_ids(tmp_path: Path) -> None:
    row = {"article_id": "a1", "source": "s", "title": "t", "clean_content": "c", "published_at": ""}
    path = tmp_path / "a.jsonl"
    write_jsonl(path, [row, row])
    with pytest.raises(ContractError):
        load_articles(path)


def test_load_preserves_vietnamese_unicode(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    write_jsonl(path, [{"article_id": "a1", "source": "s", "title": TITLE, "clean_content": CONTENT}])
    assert load_articles(path)["a1"].title == TITLE
    assert "Việt Nam" in path.read_text(encoding="utf-8")  # not \\u-escaped
    assert len(sha256_file(path)) == 64


def test_integrity_detects_problems(tmp_path: Path) -> None:
    arts = {"a1": article()}
    good = ArticleAnnotation(
        "a1",
        entities=(EntityMention("title", 0, 8, "COMPANY", "Vinamilk"),),
        events=(Event("business_deal", ("Vinamilk",), ("Vinamilk ký hợp đồng",)),),
    )
    report = check_dataset(
        arts, {"a1": good}, DatasetExpectations(articles=1, per_source=1, entities=1, events=1)
    )
    assert report.passed, report.problems
    bad = ArticleAnnotation(
        "a1",
        entities=(
            EntityMention("title", 0, 8, "COMPANY", "Vinamilk"),
            EntityMention("title", 4, 9, "PERSON", "milk "),
        ),
        events=(Event("deal", ("FPT",), ("không có trong bài",)),),
    )
    problems = check_dataset(arts, {"a1": bad}, DatasetExpectations(entities=1)).problems
    joined = " ".join(problems)
    for needle in ("expected 1 entities", "overlapping", "unknown event type", "participant", "evidence"):
        assert needle in joined


def test_integrity_detects_id_mismatch() -> None:
    report = check_dataset({"a1": article()}, {}, DatasetExpectations())
    assert not report.passed


def test_load_annotations(tmp_path: Path) -> None:
    path = tmp_path / "ann.jsonl"
    write_jsonl(
        path, [{"article_id": "a1", "entities": [], "events": [{"event_type": "other", "evidence": "x"}]}]
    )
    record = load_annotations(path)["a1"]
    assert record.events[0].evidence == ("x",)


# --- alignment ------------------------------------------------------------------------------


def test_find_occurrences_respects_word_boundaries() -> None:
    assert find_occurrences("Nam ở Namibia, Nam.", "Nam") == [0, 15]
    assert find_occurrences("", "x") == []


def test_align_expands_all_occurrences_and_unicode_offsets() -> None:
    spans, report = align_entities(article(), [EntityCandidate("Vinamilk", "COMPANY", "clean_content")])
    assert [(s.field, s.start) for s in spans] == [("clean_content", 28), ("clean_content", 59)]
    for span in spans:
        assert span.check(article()) is None
    assert report.unaligned == []


def test_align_field_correction_unaligned_conflict_and_overlap() -> None:
    candidates = [
        EntityCandidate("Việt Nam", "LOCATION", "clean_content"),  # only in title -> corrected
        EntityCandidate("Samsung", "COMPANY", "clean_content"),  # hallucinated -> unaligned
        EntityCandidate("Hà Nội", "LOCATION", "clean_content"),
        EntityCandidate("Hà Nội", "PERSON", "clean_content"),  # label conflict -> dropped
        EntityCandidate("Nguyễn Văn Nam", "PERSON", "clean_content"),
        EntityCandidate("Nam", "LOCATION", "clean_content"),  # inside longer PERSON -> overlap drop
        EntityCandidate("Hà Nội", "LOCATION", "clean_content"),  # duplicate
        EntityCandidate("FPT", "ORG", "clean_content"),  # invalid label
    ]
    spans, report = align_entities(article(), candidates)
    texts = {(s.text, s.label) for s in spans}
    assert ("Việt Nam", "LOCATION") in texts and ("Nguyễn Văn Nam", "PERSON") in texts
    assert ("Nam", "LOCATION") not in texts
    assert report.field_corrected == 1
    assert [u["text"] for u in report.unaligned] == ["Samsung"]
    assert report.label_conflicts == [{"text": "Hà Nội", "kept": "LOCATION", "dropped": "PERSON"}]
    assert report.duplicates == 1 and report.overlap_dropped == 1 and len(report.invalid) == 1


def test_align_window_restricts_occurrences() -> None:
    spans, _ = align_entities(
        article(), [EntityCandidate("Vinamilk", "COMPANY")], windows={"clean_content": (40, 95)}
    )
    assert [s.start for s in spans] == [59]


def test_merge_mentions_dedupes_chunk_overlap() -> None:
    a = EntityMention("clean_content", 0, 3, "COMPANY", "FPT")
    merged, dropped = merge_mentions([a, a, EntityMention("clean_content", 0, 2, "COMPANY", "FP")])
    assert merged == [a] and dropped == 1


# --- chunking -------------------------------------------------------------------------------


def chars(text: str) -> int:
    return len(text)


def test_single_chunk_when_fits() -> None:
    assert plan_chunks("abc\ndef", chars, 100, 10) == [TextChunk(0, 0, 7)]


def test_chunks_cover_text_with_overlap() -> None:
    text = "".join(f"đoạn {i} có nội dung.\n" for i in range(30))
    chunks = plan_chunks(text, chars, 120, 40)
    assert len(chunks) > 1
    assert_full_coverage(text, chunks)
    assert all(chars(c.slice(text)) <= 120 for c in chunks)
    assert any(b.start < a.end for a, b in zip(chunks, chunks[1:], strict=False))  # overlap exists


def test_long_paragraph_is_split() -> None:
    text = "Câu một dài. " * 50
    chunks = plan_chunks(text, chars, 100, 20)
    assert_full_coverage(text, chunks)
    assert all(c.end - c.start <= 100 for c in chunks)


def test_coverage_gap_raises() -> None:
    with pytest.raises(ChunkingError):
        assert_full_coverage("abcdef", [TextChunk(0, 0, 2), TextChunk(1, 3, 6)])
    with pytest.raises(ChunkingError):
        plan_chunks("abc", chars, 10, 10)


# --- parsing / evidence ---------------------------------------------------------------------


def test_extract_json_object_strips_think_and_fences() -> None:
    raw = '<think>\nlập luận\n</think>\n```json\n{"entities": [{"text": "FPT", "label": "COMPANY"}]}\n```'
    assert extract_json_object(raw)["entities"][0]["text"] == "FPT"
    with pytest.raises(ParseError):
        extract_json_object("không có JSON")
    with pytest.raises(ParseError):
        extract_json_object('{"entities": [')


def test_parse_entities_keeps_invalid_items() -> None:
    parsed = parse_entities(
        {
            "entities": [
                {"text": "FPT", "label": "COMPANY"},
                {"text": "", "label": "PERSON"},
                {"text": "X", "label": "ORG"},
                3,
            ]
        }
    )
    assert [c.text for c in parsed.candidates] == ["FPT"] and parsed.candidates[0].field == "clean_content"
    assert len(parsed.invalid) == 3
    with pytest.raises(ParseError):
        parse_entities({"items": []})


def test_parse_events_validates_and_dedupes_participants() -> None:
    parsed = parse_events(
        {
            "events": [
                {"event_type": "earnings", "participants": ["FPT", "FPT"], "evidence": "FPT lãi"},
                {"event_type": "merger", "participants": [], "evidence": ["x"]},
                {"event_type": "other", "participants": [], "evidence": []},
                {"event_type": "other", "participants": "FPT", "evidence": ["x"]},
            ]
        }
    )
    assert parsed.events == [Event("earnings", ("FPT",), ("FPT lãi",))]
    assert len(parsed.invalid) == 3
    assert parse_events({"events": []}).events == []


def test_ground_excerpt_exact_normalized_and_missing() -> None:
    art = article()
    exact = ground_excerpt(art, "Vinamilk và FPT hợp tác")
    assert exact is not None and exact.method == "exact" and exact.field == "clean_content"
    normalized = ground_excerpt(art, "Vinamilk  và\nFPT hợp tác")
    assert normalized is not None and normalized.method == "normalized"
    assert art.clean_content[normalized.start : normalized.end] == "Vinamilk và FPT hợp tác"
    assert ground_excerpt(art, "Samsung mua lại") is None
    folded = ground_excerpt(art, "vinamilk  và FPT HỢP TÁC")
    assert folded is not None and folded.method == "casefold"
    assert art.clean_content[folded.start : folded.end] == "Vinamilk và FPT hợp tác"


def test_dedupe_events_is_conservative() -> None:
    a = Event("business_deal", ("FPT",), ("x",))
    b = Event("business_deal", ("FPT",), ("y",))
    kept, dropped = dedupe_events([a, Event("business_deal", ("FPT",), (" x",)), b])
    assert kept == [a, b] and dropped == 1


def test_json_roundtrip_of_event() -> None:
    event = Event("other", (), ("e",))
    assert Event.from_dict(json.loads(json.dumps(event.to_dict()))) == event


def test_ground_excerpt_all_returns_every_occurrence_with_first_method() -> None:
    art = Article("x", "s", "FPT tăng trưởng", "FPT ký hợp đồng. Sau đó FPT ký hợp đồng khác.", "")
    spans = ground_excerpt_all(art, "FPT ký hợp đồng")
    assert [(s.field, s.start, s.method) for s in spans] == [
        ("clean_content", 0, "exact"),
        ("clean_content", 24, "exact"),
    ]
    assert spans[0] == ground_excerpt(art, "FPT ký hợp đồng")
    folded = ground_excerpt_all(art, "fpt KÝ hợp  đồng")
    assert len(folded) == 2 and {s.method for s in folded} == {"casefold"}
    assert ground_excerpt_all(art, "Samsung") == [] and ground_excerpt_all(art, "  ") == []
