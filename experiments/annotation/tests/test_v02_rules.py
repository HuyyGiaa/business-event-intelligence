"""Synthetic regression tests for the guideline v0.2-pilot rules (Experiments A, B, C).

Every article text here is invented; nothing comes from the corpus.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from annotation_tools.build import build_record
from annotation_tools.validator import validate_article_record

A = "a" * 64
H = "b" * 64
RUN = {"annotation_run_id": "synthetic-v02", "annotator_id": "test", "model_id": "test-model",
       "guideline_version": "v0.2-pilot", "prompt_sha256": "c" * 64}
NOW = datetime(2026, 12, 16, tzinfo=UTC)


def article(title: str, content: str) -> dict:
    return {"article_id": A, "article_version": 1, "content_hash": H, "title": title,
            "clean_content": content}


def q(quote: str, field: str = "clean_content", occurrence: int | None = None) -> dict:
    span = {"field": field, "quote": quote}
    if occurrence is not None:
        span["occurrence"] = occurrence
    return span


def mention(n: int, company: str, span: dict) -> dict:
    return {"mention_id": f"m{n}", "label": "COMPANY", "company_id": company, "span": span}


def company(cid: str, name: str) -> dict:
    return {"company_id": cid, "canonical_name": name, "industry": "unknown", "industry_evidence": []}


def event(eid: str, etype: str, trigger: dict, evidence: list[dict], participants: list[tuple],
          status: str = "occurred", event_date: str | None = None,
          time_expression: str | None = None) -> dict:
    return {"event_id": eid, "event_type": etype, "summary": "Tóm tắt tổng hợp.", "trigger": trigger,
            "evidence": evidence, "participants": [{"company_id": c, "role": r} for c, r in participants],
            "event_date": event_date, "time_expression": time_expression, "status": status, "object": None}


def impact(cid: str, events: list[str], label: str | None, evidence: list[dict],
           timing: str = "realized") -> dict:
    return {"company_id": cid, "event_ids": events, "impact": label,
            "status": "LABELED" if label else "NEEDS_REVIEW", "evidence": evidence,
            "effect_timing": timing if label else "unclear", "reason": "Lý do tổng hợp."}


def draft(entities, companies, events=(), impacts=()) -> dict:
    events = list(events)
    return {"article_id": A, "entities": list(entities), "companies": list(companies),
            "events": events, "primary_event_id": events[0]["event_id"] if events else None,
            "target_impacts": list(impacts), "review_flags": [], "notes": None}


def build(d: dict, art: dict, run: dict = RUN) -> tuple[dict | None, dict]:
    return build_record(d, art, run, now=NOW)


# --- Experiment A ---------------------------------------------------------------------------

def test_company_substring_inside_product_phrase_is_accepted() -> None:
    art = article("Ra mắt ô tô điện VinFast mới", "Khách hàng chọn ứng dụng BankX iPay Mobile.")
    d = draft([mention(1, "c1", q("VinFast", "title")), mention(2, "c2", q("BankX"))],
              [company("c1", "VinFast"), company("c2", "BankX")])
    record, outcome = build(d, art)
    assert record is not None, outcome


@pytest.mark.parametrize("text", ["VCCI", "Ngân hàng Nhà nước", "NHNN",
                                  "Liên đoàn Thương mại và Công nghiệp Việt Nam", "Hiệp hội Ngân hàng"])
def test_regulators_and_associations_are_errors_in_v02(text: str) -> None:
    art = article("Tin", f"{text} công bố kết quả.")
    d = draft([mention(1, "c1", q(text))], [company("c1", text)])
    record, outcome = build(d, art)
    assert record is None and any("regulator/public body/association" in e for e in outcome["errors"])


def test_regulator_stays_a_warning_for_v01_records() -> None:
    art = article("Tin", "VCCI công bố kết quả.")
    d = draft([mention(1, "c1", q("VCCI"))], [company("c1", "VCCI")])
    record, outcome = build(d, art, dict(RUN, guideline_version="v0.1-pilot", prompt_sha256=None))
    assert record is not None and any("regulator" in w for w in outcome["warnings"])


@pytest.mark.parametrize("text", ["Doanh nghiệp FPT", "hãng Ziaja", "thương hiệu Ziaja", "cổ phiếu FPT",
                                  "công ty FPT"])
def test_generic_descriptors_are_outside_the_span(text: str) -> None:
    art = article("Tin", f"Theo {text} doanh thu tăng.")
    d = draft([mention(1, "c1", q(text))], [company("c1", "FPT")])
    record, outcome = build(d, art)
    assert record is None and any("generic descriptor" in e for e in outcome["errors"])


def test_descriptive_cong_ty_is_flagged_but_legal_name_is_not() -> None:
    art = article("Tin", "Công ty Hanel và Công ty Cổ phần Hanel cùng có mặt.")
    d = draft([mention(1, "c1", q("Công ty Hanel")), mention(2, "c1", q("Công ty Cổ phần Hanel"))],
              [company("c1", "Công ty Cổ phần Hanel")])
    _, outcome = build(d, art)
    flagged = [w for w in outcome["warnings"] if "without a legal form" in w]
    assert len(flagged) == 1 and "'Công ty Hanel'" in flagged[0]


def test_unlabelled_occurrence_of_a_labelled_name_is_flagged() -> None:
    art = article("Tin", "Ziaja mở rộng. Ông Bartosz Ziaja phát biểu. Ziaja tăng trưởng.")
    d = draft([mention(1, "c1", q("Ziaja", occurrence=1))], [company("c1", "Ziaja")])
    _, outcome = build(d, art)
    unlabelled = [w for w in outcome["warnings"] if "unlabelled occurrence" in w]
    assert len(unlabelled) == 2


def test_model_run_requires_prompt_hash() -> None:
    art = article("Tin", "FPT tăng.")
    d = draft([mention(1, "c1", q("FPT"))], [company("c1", "FPT")])
    record, outcome = build(d, art, dict(RUN, prompt_sha256=None))
    assert record is None and any("prompt_sha256" in e for e in outcome["errors"])
    human, _ = build(d, art, dict(RUN, model_id=None, prompt_sha256=None))
    assert human is not None


# --- Experiment B ---------------------------------------------------------------------------

def _earnings_article() -> dict:
    return article("Ngân hàng X báo kết quả",
                   "Tính đến ngày 30/9/2026, dư nợ của Ngân hàng X tăng 12%. Lễ ký diễn ra ngày 11/10.")


def _earnings_draft(**event_kwargs) -> dict:
    ev = event("e1", "earnings", q("dư nợ của Ngân hàng X tăng 12%"),
               [q("Tính đến ngày 30/9/2026, dư nợ của Ngân hàng X tăng 12%.")], [("c1", "actor")],
               **event_kwargs)
    return draft([mention(1, "c1", q("Ngân hàng X"))], [company("c1", "Ngân hàng X")], [ev])


def test_reporting_cutoff_is_not_an_event_date() -> None:
    record, outcome = build(_earnings_draft(event_date="2026-09-30",
                                            time_expression="Tính đến ngày 30/9/2026"),
                            _earnings_article())
    assert record is None and any("reporting cut-off" in e for e in outcome["errors"])
    ok, outcome = build(_earnings_draft(time_expression="Tính đến ngày 30/9/2026"), _earnings_article())
    assert ok is not None, outcome


def test_event_date_must_be_stated_in_evidence() -> None:
    record, outcome = build(_earnings_draft(event_date="2026-12-16"), _earnings_article())
    assert record is None and any("not stated in evidence" in e for e in outcome["errors"])


def test_explicit_day_month_supports_event_date() -> None:
    art = article("FPT ký hợp đồng", "FPT ký hợp đồng ngày 11/10 với Viettel.")
    ev = event("e1", "business_deal", q("ký hợp đồng", "title"), [q("FPT ký hợp đồng ngày 11/10 với Viettel.")],
               [("c1", "actor"), ("c2", "counterparty")], event_date="2026-10-11", time_expression="ngày 11/10")
    d = draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT")), mention(3, "c2", q("Viettel"))],
              [company("c1", "FPT"), company("c2", "Viettel")], [ev])
    record, outcome = build(d, art)
    assert record is not None, outcome


def test_bank_rate_programme_and_credit_growth_use_v02_labels() -> None:
    art = article("Ngân hàng X giảm lãi suất",
                  "Ngân hàng X giảm lãi suất cho vay 2%/năm. Dư nợ của Ngân hàng X tăng 12% trong quý III/2026.")
    rate = event("e1", "product_operations", q("giảm lãi suất", "title"),
                 [q("Ngân hàng X giảm lãi suất cho vay 2%/năm.")], [("c1", "actor")])
    credit = event("e2", "earnings", q("tăng 12%"), [q("Dư nợ của Ngân hàng X tăng 12% trong quý III/2026.")],
                   [("c1", "actor")], time_expression="quý III/2026")
    d = draft([mention(1, "c1", q("Ngân hàng X", "title")), mention(2, "c1", q("Ngân hàng X", occurrence=1)),
               mention(3, "c1", q("Ngân hàng X", occurrence=2))],
              [company("c1", "Ngân hàng X")], [rate, credit])
    record, outcome = build(d, art)
    assert record is not None, outcome
    assert [e["event_type"] for e in record["events"]] == ["product_operations", "earnings"]


def test_individual_award_article_can_have_no_event() -> None:
    art = article("Chủ tịch Hanel được vinh danh", "Bà A, Chủ tịch Hanel, nhận danh hiệu doanh nhân.")
    d = draft([mention(1, "c1", q("Hanel", "title")), mention(2, "c1", q("Hanel"))], [company("c1", "Hanel")])
    record, outcome = build(d, art)
    assert record is not None and record["events"] == [] and record["primary_event_id"] is None, outcome


# --- Experiment C ---------------------------------------------------------------------------

def _charging_article() -> dict:
    return article("Trạm sạc đi vào hoạt động",
                   "V-Green đưa trạm sạc vào hoạt động với 866 cổng. V-Green có kế hoạch xây thêm 99 trạm.")


def _charging_draft(impacts) -> dict:
    opened = event("e1", "product_operations", q("đi vào hoạt động", "title"),
                   [q("V-Green đưa trạm sạc vào hoạt động với 866 cổng.")], [("c1", "actor")])
    planned = event("e2", "product_operations", q("kế hoạch xây thêm 99 trạm"),
                    [q("V-Green có kế hoạch xây thêm 99 trạm.")], [("c1", "actor")], status="planned")
    return draft([mention(1, "c1", q("V-Green", occurrence=1)), mention(2, "c1", q("V-Green", occurrence=2))],
                 [company("c1", "V-Green")], [opened, planned], impacts)


def test_realized_capacity_expansion_can_be_positive() -> None:
    d = _charging_draft([impact("c1", ["e1"], "positive", [q("V-Green đưa trạm sạc vào hoạt động với 866 cổng.")])])
    record, outcome = build(d, _charging_article())
    assert record is not None, outcome


def test_plan_alone_cannot_give_realized_positive() -> None:
    d = _charging_draft([impact("c1", ["e2"], "positive", [q("V-Green có kế hoạch xây thêm 99 trạm.")])])
    record, outcome = build(d, _charging_article())
    assert record is None and any("planned/announced events only" in e for e in outcome["errors"])


def test_expected_effect_is_flagged_for_review() -> None:
    d = _charging_draft([impact("c1", ["e2"], "positive", [q("V-Green có kế hoạch xây thêm 99 trạm.")],
                                timing="expected")])
    record, outcome = build(d, _charging_article())
    assert record is not None and any("expected effect" in w for w in outcome["warnings"])


def test_impact_target_not_participant_is_flagged() -> None:
    art = article("FPT ký hợp đồng", "FPT ký hợp đồng. Viettel được nhắc tới.")
    ev = event("e1", "business_deal", q("ký hợp đồng", "title"), [q("FPT ký hợp đồng.")], [("c1", "actor")])
    d = draft([mention(1, "c1", q("FPT", "title")), mention(2, "c1", q("FPT")), mention(3, "c2", q("Viettel"))],
              [company("c1", "FPT"), company("c2", "Viettel")], [ev],
              [impact("c2", ["e1"], None, [])])
    record, outcome = build(d, art)
    assert record is not None and any("not a participant" in w for w in outcome["warnings"])


def test_needs_review_never_carries_a_label() -> None:
    d = _charging_draft([impact("c1", ["e1"], None, [])])
    d["target_impacts"][0]["impact"] = "neutral"
    record, outcome = build(d, _charging_article())
    assert record is None


def test_guideline_v02_synthetic_record_is_valid() -> None:
    from test_validator import ARTICLE, GUIDELINE_RECORD

    record = {**GUIDELINE_RECORD, "metadata": dict(GUIDELINE_RECORD["metadata"], guideline_version="v0.2-pilot")}
    assert validate_article_record(record, ARTICLE) == ([], [])
