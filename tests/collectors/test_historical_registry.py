"""Rights-gate behavior for the Phase 2 historical source registry."""

from __future__ import annotations

import json

import pytest

from se363_collectors.historical.registry import (
    SourceDisposition,
    SourceRecord,
    load_source_registry,
)


def test_registry_audits_ten_candidates_and_keeps_priority_publishers_closed() -> None:
    """Catch a shortlist that silently omits candidates or upgrades blocked publishers."""

    records = load_source_registry()
    by_source = {record.source: record for record in records}

    assert len(records) >= 10
    assert {
        "cafef",
        "vnexpress",
        "tuoitre",
        "vietstock",
        "vneconomy",
        "vietnambiz",
        "vnbusiness",
        "worldbank",
        "baochinhphu",
        "hnx-hose",
    }.issubset(by_source)
    assert by_source["worldbank"].approved_for_fulltext is True
    assert by_source["worldbank"].approved_for_ml is False
    # Owner decision 2026-12-14: the five Phase 2 publishers may enter the bounded
    # coursework corpus, but no publisher licence covers annotation or training.
    for source in ("cafef", "vnexpress", "tuoitre", "baodautu", "thoibaonganhang"):
        assert by_source[source].approved_for_fulltext is True
        assert by_source[source].approved_for_ml is False
        assert "NOT verified" in by_source[source].rights_scope
    for source in ("vietstock", "vnbusiness", "vneconomy", "vietnambiz"):
        assert by_source[source].approved_for_fulltext is False


def test_fulltext_approval_requires_evidence_attribution_and_all_actions() -> None:
    """Catch technical accessibility being mistaken for a complete reuse grant."""

    base = {
        "source": "example",
        "base_domain": "example.test",
        "discovery_method": "archive",
        "historical_range": "unknown",
        "categories": ["business"],
        "extraction_feasibility": "HTTP_HTML",
        "fulltext_availability": "AVAILABLE",
        "robots_access": "VERIFY_PER_RUN",
        "rights_scope": "educational use",
        "permitted_actions": ["collect", "store", "annotate", "ml"],
        "rate_limit": "1 request/second",
        "sample_quality": "not sampled",
        "disposition": "FULLTEXT_APPROVED",
        "evidence_urls": ["https://example.test/terms"],
        "attribution": "Example",
    }
    assert SourceRecord.from_mapping(base).approved_for_fulltext is True
    assert SourceRecord.from_mapping(base).approved_for_ml is True

    for missing in ("collect", "store"):
        payload = dict(base)
        payload["permitted_actions"] = [
            action for action in base["permitted_actions"] if action != missing
        ]
        with pytest.raises(ValueError, match="full-text approval"):
            SourceRecord.from_mapping(payload)

    no_ml = dict(base)
    no_ml["permitted_actions"] = ["collect", "store"]
    assert SourceRecord.from_mapping(no_ml).approved_for_fulltext is True
    assert SourceRecord.from_mapping(no_ml).approved_for_ml is False

    no_attribution = dict(base)
    no_attribution["attribution"] = None
    with pytest.raises(ValueError, match="attribution"):
        SourceRecord.from_mapping(no_attribution)


def test_registry_rejects_unknown_disposition() -> None:
    """Catch typoed status values that would bypass a closed policy branch."""

    payload = json.loads(
        SourceRecord(
            source="closed",
            base_domain="closed.test",
            discovery_method="none",
            historical_range="unknown",
            categories=("business",),
            extraction_feasibility="UNKNOWN",
            fulltext_availability="UNKNOWN",
            robots_access="UNKNOWN",
            rights_scope="not verified",
            permitted_actions=(),
            rate_limit="none",
            sample_quality="not sampled",
            disposition=SourceDisposition.NEEDS_VERIFICATION,
            evidence_urls=("https://closed.test/terms",),
            attribution=None,
        ).to_json()
    )
    payload["disposition"] = "ACCESSIBLE"
    with pytest.raises(ValueError, match="disposition"):
        SourceRecord.from_mapping(payload)
