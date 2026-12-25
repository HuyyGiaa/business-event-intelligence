"""Turn an annotator draft into a validated article annotation record.

A draft has the record's shape minus provenance, but every span is written as a quote:
``{"field": "clean_content", "quote": "...", "occurrence": 2}`` (``occurrence`` only when
the quote repeats). The builder resolves quotes to exact offsets, copies the article
version and content hash from the snapshot, fills provenance from the run configuration
at runtime, then validates. Ungroundable quotes or invariant violations produce a failure
entry instead of a record; nothing is truncated or invented.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from annotation_tools import spans
from annotation_tools.validator import V03, validate_article_record

RUN_KEYS = ("annotation_run_id", "annotator_id", "model_id", "guideline_version", "prompt_sha256")


def _resolve(article: Mapping[str, Any], draft_span: Mapping[str, Any]) -> dict:
    extra = set(draft_span) - {"field", "quote", "occurrence"}
    if extra:
        raise spans.SpanError(f"unexpected draft span keys {sorted(extra)}")
    return spans.resolve(article, draft_span["field"], draft_span["quote"], draft_span.get("occurrence"))


def resolve_draft(draft: Mapping[str, Any], article: Mapping[str, Any]) -> dict:
    """Return the record body with every quoted span resolved (raises ``SpanError``)."""

    body = copy.deepcopy(dict(draft))
    for entity in body.get("entities", []):
        entity["span"] = _resolve(article, entity["span"])
    for company in body.get("companies", []):
        company["industry_evidence"] = [_resolve(article, s) for s in company["industry_evidence"]]
    for event in body.get("events", []):
        event["trigger"] = _resolve(article, event["trigger"])
        event["evidence"] = [_resolve(article, s) for s in event["evidence"]]
    for impact in body.get("target_impacts", []):
        impact["evidence"] = [_resolve(article, s) for s in impact["evidence"]]
    return body


def build_record(
    draft: Mapping[str, Any],
    article: Mapping[str, Any],
    run: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> tuple[dict | None, dict]:
    """Return ``(record, outcome)``; ``record`` is ``None`` when the draft is rejected."""

    article_id = draft.get("article_id")
    outcome: dict[str, Any] = {"article_id": article_id, "errors": [], "warnings": []}
    annotator_flags = list(draft.get("review_flags", []))
    notes = draft.get("notes")
    body = {k: v for k, v in draft.items() if k not in ("review_flags", "notes")}
    try:
        body = resolve_draft(body, article)
    except (spans.SpanError, KeyError, TypeError) as error:
        outcome["errors"].append(f"span resolution: {error}")
        return None, outcome
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fields = ["entities", "companies", "events", "primary_event_id"]
    if run["guideline_version"] != V03:  # legacy runs still carried Experiment C
        fields.append("target_impacts")
    record = {
        "article_id": article_id,
        "article_version": article["article_version"],
        "content_hash": article["content_hash"],
        **{k: body.get(k) for k in fields},
        "metadata": {
            **{k: run[k] for k in RUN_KEYS},
            "annotated_at": stamp,
            "review_status": "NOT_REVIEWED",
            "review_flags": annotator_flags,
            "notes": notes,
        },
    }
    unknown = set(body) - {"article_id", *fields}
    if unknown:
        outcome["errors"].append(f"unknown draft fields {sorted(unknown)}")
        return None, outcome
    errors, warnings = validate_article_record(record, article)
    outcome["errors"], outcome["warnings"] = errors, warnings
    if errors:
        return None, outcome
    record["metadata"]["review_flags"] = annotator_flags + [f"auto: {w}" for w in warnings]
    return record, outcome
