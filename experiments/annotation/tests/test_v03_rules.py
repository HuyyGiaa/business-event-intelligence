"""Synthetic regression tests for guideline v0.3-pilot (A/B only) and legacy compatibility.

Every article text here is invented; nothing comes from the corpus.
"""

from __future__ import annotations

import copy

from test_v02_rules import NOW, RUN, article, build, company, draft, event, impact, mention, q
from test_validator import ARTICLE, GUIDELINE_RECORD

from annotation_tools.build import build_record
from annotation_tools.validator import (
    ARTICLE_SCHEMA,
    ARTICLE_SCHEMA_V03,
    article_schema_for,
    schema_errors,
    validate_article_record,
)

RUN_V03 = dict(RUN, guideline_version="v0.3-pilot")


def v03_record() -> dict:
    record = {k: v for k, v in copy.deepcopy(GUIDELINE_RECORD).items() if k != "target_impacts"}
    record["metadata"]["guideline_version"] = "v0.3-pilot"
    return record


def ab_draft(entities, companies, events=()) -> dict:
    d = draft(entities, companies, events)
    d.pop("target_impacts")
    return d


def build3(d: dict, art: dict) -> tuple[dict | None, dict]:
    return build_record(d, art, RUN_V03, now=NOW)


# --- schema selection and legacy compatibility ------------------------------------------------

def test_guideline_v03_synthetic_record_is_valid() -> None:
    assert article_schema_for(v03_record()) == ARTICLE_SCHEMA_V03
    assert validate_article_record(v03_record(), ARTICLE) == ([], [])


def test_v03_rejects_target_impacts() -> None:
    record = v03_record()
    record["target_impacts"] = []
    assert any("target_impacts" in e for e in schema_errors(record, ARTICLE_SCHEMA_V03))
    errors, _ = validate_article_record(record, ARTICLE)
    assert errors


def test_v03_rejects_legacy_version_string_in_v03_schema() -> None:
    record = v03_record()
    record["metadata"]["guideline_version"] = "v0.2-pilot"  # then target_impacts is required again
    errors, _ = validate_article_record(record, ARTICLE)
    assert any("target_impacts" in e for e in errors)


def test_legacy_v01_and_v02_records_keep_validating_with_legacy_schema() -> None:
    for version in ("v0.1-pilot", "v0.2-pilot"):
        record = copy.deepcopy(GUIDELINE_RECORD)
        record["metadata"]["guideline_version"] = version
        assert article_schema_for(record) == ARTICLE_SCHEMA
        assert validate_article_record(record, ARTICLE) == ([], [])


def test_legacy_schema_does_not_accept_v03_version() -> None:
    record = copy.deepcopy(GUIDELINE_RECORD)
    record["metadata"]["guideline_version"] = "v0.3-pilot"  # has target_impacts -> v0.3 schema rejects
    errors, _ = validate_article_record(record, ARTICLE)
    assert errors


def test_v02_strict_rules_are_unchanged_for_legacy_records() -> None:
    art = article("Tin", "Theo Doanh nghiệp FPT doanh thu tăng.")
    d = draft([mention(1, "c1", q("Doanh nghiệp FPT"))], [company("c1", "FPT")])
    record, outcome = build(d, art)  # v0.2 run config
    assert record is None and any("generic descriptor" in e for e in outcome["errors"])


# --- builder ----------------------------------------------------------------------------------

def test_builder_v03_omits_target_impacts() -> None:
    art = article("FPT ra mắt sản phẩm", "FPT ra mắt sản phẩm mới.")
    ev = event("e1", "product_operations", q("ra mắt", "title"), [q("FPT ra mắt sản phẩm mới.")], [("c1", "actor")])
    d = ab_draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT"))], [company("c1", "FPT")], [ev])
    record, outcome = build3(d, art)
    assert record is not None, outcome
    assert "target_impacts" not in record and record["metadata"]["guideline_version"] == "v0.3-pilot"


def test_builder_v03_rejects_draft_with_impacts() -> None:
    art = article("FPT ra mắt sản phẩm", "FPT ra mắt sản phẩm mới.")
    ev = event("e1", "product_operations", q("ra mắt", "title"), [q("FPT ra mắt sản phẩm mới.")], [("c1", "actor")])
    d = draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT"))], [company("c1", "FPT")], [ev],
              [impact("c1", ["e1"], None, [])])
    record, outcome = build3(d, art)
    assert record is None and any("target_impacts" in e for e in outcome["errors"])


def test_v03_model_run_requires_prompt_hash() -> None:
    art = article("Tin", "FPT tăng.")
    d = ab_draft([mention(1, "c1", q("FPT"))], [company("c1", "FPT")])
    record, outcome = build_record(d, art, dict(RUN_V03, prompt_sha256=None), now=NOW)
    assert record is None and any("prompt_sha256" in e for e in outcome["errors"])


# --- A ----------------------------------------------------------------------------------------

def test_v03_regulator_is_still_an_error() -> None:
    art = article("Tin", "VCCI công bố kết quả.")
    record, outcome = build3(ab_draft([mention(1, "c1", q("VCCI"))], [company("c1", "VCCI")]), art)
    assert record is None and any("regulator" in e for e in outcome["errors"])


def test_v03_generic_descriptor_is_a_review_warning_not_a_hard_rule() -> None:
    art = article("Tin", "Theo Doanh nghiệp FPT doanh thu tăng.")
    record, outcome = build3(ab_draft([mention(1, "c1", q("Doanh nghiệp FPT"))], [company("c1", "FPT")]), art)
    assert record is not None and any("generic descriptor" in w for w in outcome["warnings"])


def test_v03_company_substring_in_product_phrase_and_unlabelled_repeat() -> None:
    art = article("Ra mắt ô tô điện VinFast", "Ông Nguyễn VinFast phát biểu. Khách chọn ô tô điện VinFast.")
    d = ab_draft([mention(1, "c1", q("VinFast", "title")), mention(2, "c1", q("VinFast", occurrence=2))],
                 [company("c1", "VinFast")])
    record, outcome = build3(d, art)
    assert record is not None, outcome
    assert sum("unlabelled occurrence" in w for w in outcome["warnings"]) == 1


def test_v03_nested_spans_rejected() -> None:
    art = article("Tin", "Công ty Cổ phần FPT tăng.")
    d = ab_draft([mention(1, "c1", q("Công ty Cổ phần FPT")), mention(2, "c1", q("FPT"))], [company("c1", "FPT")])
    record, outcome = build3(d, art)
    assert record is None and any("overlapping" in e for e in outcome["errors"])


# --- B ----------------------------------------------------------------------------------------

def test_v03_no_event_article_is_valid() -> None:
    art = article("Du lịch cuối tuần: năm địa điểm đẹp", "Năm địa điểm đẹp cho cuối tuần.")
    record, outcome = build3(ab_draft([], []), art)
    assert record is not None and record["events"] == [] and record["primary_event_id"] is None, outcome


def test_v03_primary_event_must_exist() -> None:
    art = article("FPT ra mắt sản phẩm", "FPT ra mắt sản phẩm mới.")
    ev = event("e1", "product_operations", q("ra mắt", "title"), [q("FPT ra mắt sản phẩm mới.")], [("c1", "actor")])
    d = ab_draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT"))], [company("c1", "FPT")], [ev])
    d["primary_event_id"] = "e2"
    record, outcome = build3(d, art)
    assert record is None and any("primary_event_id" in e for e in outcome["errors"])


def test_v03_policy_event_without_company() -> None:
    art = article("Ngân hàng Nhà nước ban hành quy định mới", "Ngân hàng Nhà nước ban hành quy định mới về tín dụng.")
    ev = event("e1", "legal_regulatory", q("ban hành quy định mới", "title"),
               [q("Ngân hàng Nhà nước ban hành quy định mới về tín dụng.")], [])
    record, outcome = build3(ab_draft([], [], [ev]), art)
    assert record is not None, outcome


def test_v03_unsupported_or_cutoff_dates_are_warnings() -> None:
    art = article("Ngân hàng X báo kết quả", "Tính đến ngày 30/9/2026, dư nợ của Ngân hàng X tăng 12%.")
    ev = event("e1", "earnings", q("dư nợ của Ngân hàng X tăng 12%"),
               [q("Tính đến ngày 30/9/2026, dư nợ của Ngân hàng X tăng 12%.")], [("c1", "actor")],
               event_date="2026-09-30", time_expression="Tính đến ngày 30/9/2026")
    d = ab_draft([mention(1, "c1", q("Ngân hàng X"))], [company("c1", "Ngân hàng X")], [ev])
    record, outcome = build3(d, art)
    assert record is not None and any("reporting cut-off" in w for w in outcome["warnings"])
    ev["event_date"], ev["time_expression"] = "2026-12-16", None
    record, outcome = build3(d, art)
    assert record is not None and any("not stated in evidence" in w for w in outcome["warnings"])


def test_v03_participant_must_reference_known_company() -> None:
    art = article("FPT ký hợp đồng", "FPT ký hợp đồng.")
    ev = event("e1", "business_deal", q("ký hợp đồng", "title"), [q("FPT ký hợp đồng.")],
               [("c1", "actor"), ("c9", "counterparty")])
    d = ab_draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT"))], [company("c1", "FPT")], [ev])
    record, outcome = build3(d, art)
    assert record is None and any("c9" in e for e in outcome["errors"])
