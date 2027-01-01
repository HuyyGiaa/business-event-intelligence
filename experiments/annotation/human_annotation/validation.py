"""Deterministic checks for one work record: the v0.4 core validator plus tool-level and argument checks.

Nothing here suggests labels. Errors block "completed"; warnings must be acknowledged by the annotator.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from annotation_tools import spans, v04

ARGUMENT_TYPES = ("earnings", "business_deal")
ROLES = ("actor", "counterparty", "affected", "other", None)
ARTICLE_FLAGS = (
    "SOURCE_TRUNCATED",
    "SOURCE_GARBLED",
    "SOURCE_PLACEHOLDER",
    "ENTITY_AMBIGUOUS",
    "SPAN_AMBIGUOUS",
    "EVENT_CENTRALITY_AMBIGUOUS",
    "EVENT_SPLIT_MERGE",
    "PARTICIPANT_AMBIGUOUS",
    "EVIDENCE_AMBIGUOUS",
)
ARGUMENT_FLAGS = (
    "ARG_ROLE_AMBIGUOUS",
    "ARG_VALUE_AMBIGUOUS",
    "ARG_DATE_AMBIGUOUS",
    "ARG_EVENT_ATTACHMENT_AMBIGUOUS",
)
ARGUMENT_SCHEMA = Path(__file__).resolve().parent / "schemas" / "argument_annotation_v0.5-draft.schema.json"


@cache
def _argument_validator() -> Draft202012Validator:
    schema = json.loads(ARGUMENT_SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def to_core(work: dict[str, Any]) -> dict[str, Any]:
    """The closed v0.4 core record: entities sorted by position, events in the annotator's order."""

    entities = sorted(
        ({k: e[k] for k in ("field", "start", "end", "text", "label")} for e in work.get("entities", [])),
        key=lambda e: (0 if e["field"] == "title" else 1, e["start"], e["end"], e["label"]),
    )
    events = [
        {
            "event_type": ev.get("event_type"),
            "participants": list(ev.get("participants", [])),
            "evidence": [s["text"] for s in ev.get("evidence", [])],
        }
        for ev in work.get("events", [])
    ]
    return {"article_id": work["article_id"], "entities": entities, "events": events}


def core_sha256(core: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest()


def _combining_edge(source: str, start: int, end: int) -> bool:
    return bool(unicodedata.combining(source[start])) or (
        end < len(source) and bool(unicodedata.combining(source[end]))
    )


SCHEMA_VERSION = "argument-annotation-v0.5-draft.2"
EARNINGS_SLOTS = ("company", "reporting_period")
DEAL_SLOTS = ("deal_object", "deal_value", "time_expression")
DATE_BASES = ("explicit", "relative_to_published_at")


def empty_slot() -> dict[str, Any]:
    return {"status": "unreviewed", "value": None, "evidence": []}


def empty_arguments(event_type: str) -> dict[str, Any]:
    """The argument tree of a new event: every field unreviewed."""

    if event_type == "earnings":
        return {
            "company": empty_slot(),
            "reporting_period": empty_slot(),
            "metrics": {"status": "unreviewed", "items": []},
        }
    return {
        "parties": {"status": "unreviewed", "items": []},
        "deal_object": empty_slot(),
        "deal_value": empty_slot(),
        "time_expression": empty_slot(),
        "event_date": {"status": "unreviewed", "value": None, "basis": None},
    }


def argument_entry(work: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """The stored argument entry of an in-scope event, or an all-unreviewed one."""

    entry = (work.get("arguments") or {}).get(event.get("uid", ""))
    if not entry or entry.get("event_type") != event.get("event_type"):
        return {
            "event_type": event.get("event_type"),
            "values": empty_arguments(event["event_type"]),
            "flags": [],
        }
    return entry


def core_event_sha256(core_event: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(core_event).encode("utf-8")).hexdigest()


def argument_record(
    work: dict[str, Any], index: int, event: dict[str, Any], core_event: dict[str, Any]
) -> dict | None:
    if event.get("event_type") not in ARGUMENT_TYPES:
        return None
    entry = argument_entry(work, event)
    return {
        "schema_version": SCHEMA_VERSION,
        "article_id": work["article_id"],
        "event_uid": event["uid"],
        "event_index": index,
        "event_type": event["event_type"],
        "core_event_sha256": core_event_sha256(core_event),
        "arguments": entry["values"],
        "flags": sorted(entry.get("flags") or []),
    }


def iter_slots(values: dict[str, Any]):
    """Yield (path, slot) for every extractive slot, list slot and date slot of an argument tree."""

    for key, slot in values.items():
        if not isinstance(slot, dict):
            continue
        yield key, slot
        for k, item in enumerate(slot.get("items") or []):
            if not isinstance(item, dict):
                continue
            for sub, sub_slot in item.items():
                if isinstance(sub_slot, dict):
                    yield f"{key}/{k}/{sub}", sub_slot


def unreviewed_fields(values: dict[str, Any]) -> list[str]:
    out = [path for path, slot in iter_slots(values) if slot.get("status") == "unreviewed"]
    for k, party in enumerate((values.get("parties") or {}).get("items") or []):
        if isinstance(party, dict) and party.get("role") == "unreviewed":
            out.append(f"parties/{k}/role")
    return out


def outside_event_evidence(values: dict[str, Any], event: dict[str, Any]) -> list[str]:
    """Paths of argument values with no span inside an event-evidence span (analysis only, not a label)."""

    ev_spans = [s for s in event.get("evidence", []) if isinstance(s, dict)]
    out = []
    for path, slot in iter_slots(values):
        spans_ = slot.get("evidence") or []
        if (
            slot.get("status") == "filled"
            and spans_
            and not any(
                e["field"] == a.get("field")
                and e["start"] <= a.get("start", -1)
                and a.get("end", 10**9) <= e["end"]
                for a in spans_
                for e in ev_spans
            )
        ):
            out.append(path)
    return out


def _check_tree(values: dict[str, Any], article: dict[str, Any], where: str) -> list[str]:
    errors: list[str] = []
    for path, slot in iter_slots(values):
        if "items" in slot or "basis" in slot:
            continue
        for k, span in enumerate(slot.get("evidence") or []):
            problem = spans.check(article, span) if isinstance(span, dict) else "not a span"
            if problem:
                errors.append(f"{where} {path}/evidence/{k}: {problem}")
            elif span["text"] != slot.get("value"):
                errors.append(
                    f"{where} {path}: value {slot.get('value')!r} differs from its span text {span['text']!r}"
                )
    for k, item in enumerate((values.get("metrics") or {}).get("items") or []):
        if isinstance(item, dict) and (item.get("metric") or {}).get("status") == "not_stated":
            errors.append(f"{where} metrics/{k}: metric name is required (remove the pair instead)")
    for k, item in enumerate((values.get("parties") or {}).get("items") or []):
        if isinstance(item, dict) and (item.get("name") or {}).get("status") == "not_stated":
            errors.append(f"{where} parties/{k}: party name is required (remove the party instead)")
    date_slot = values.get("event_date")
    if isinstance(date_slot, dict) and date_slot.get("status") == "filled":
        try:
            date.fromisoformat(str(date_slot.get("value")))
        except ValueError:
            errors.append(f"{where} event_date: {date_slot.get('value')!r} is not a valid ISO date")
        if (values.get("time_expression") or {}).get("status") != "filled":
            errors.append(f"{where} event_date: needs a filled time_expression")
    return errors


def validate_arguments(
    work: dict[str, Any], article: dict[str, Any]
) -> tuple[list[str], list[str], list[str]]:
    """Return (errors, warnings, unreviewed) for the argument entries of all in-scope events."""

    errors: list[str] = []
    warnings: list[str] = []
    unreviewed: list[str] = []
    core = to_core(work)
    uids = {ev.get("uid") for ev in work.get("events", [])}
    for uid in work.get("arguments") or {}:
        if uid not in uids:
            warnings.append(f"argument of a deleted event ({uid}) is ignored and not exported")
    for index, event in enumerate(work.get("events", [])):
        record = argument_record(work, index, event, core["events"][index])
        if record is None:
            continue
        where = f"argument (sự kiện {index + 1}, {event['event_type']})"
        for e in sorted(_argument_validator().iter_errors(record), key=lambda e: list(e.absolute_path)):
            errors.append(f"{where} {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message[:200]}")
        errors += _check_tree(record["arguments"], article, where)
        missing = unreviewed_fields(record["arguments"])
        if missing:
            unreviewed.append(
                f"sự kiện {index + 1} ({event['event_type']}): {len(missing)} trường argument chưa xem xét"
            )
    return errors, warnings, unreviewed


def validate_work(work: dict[str, Any], article: dict[str, Any]) -> dict[str, Any]:
    """Return {errors, warnings, completion_blockers, core_sha256, ...} for one work record."""

    core = to_core(work)
    errors, warnings = v04.validate_record(core, article)
    for index, event in enumerate(work.get("events", [])):
        if not event.get("event_type"):
            errors.append(f"events/{index}: event type not chosen")
        for k, span in enumerate(event.get("evidence", [])):
            problem = spans.check(article, span)
            if problem:
                errors.append(f"events/{index}/evidence/{k}: {problem}")
    for index, entity in enumerate(core["entities"]):
        if not spans.check(article, entity) and _combining_edge(
            article[entity["field"]], entity["start"], entity["end"]
        ):
            warnings.append(f"entities/{index}: span {entity['text']!r} cuts through a combining mark")
    unknown = set(work.get("flags") or []) - set(ARTICLE_FLAGS)
    if unknown:
        errors.append(f"unknown flags: {sorted(unknown)}")
    arg_errors, arg_warnings, unreviewed = validate_arguments(work, article)
    errors += arg_errors
    warnings += arg_warnings
    blockers = []
    if errors:
        blockers.append("còn lỗi cấu trúc (xem danh sách lỗi)")
    blockers += unreviewed
    warnings_sha = hashlib.sha256(canonical_json(sorted(warnings)).encode("utf-8")).hexdigest()
    if warnings and work.get("warnings_acknowledged") != warnings_sha:
        blockers.append("chưa xác nhận đã xem các cảnh báo")
    if not work.get("read_to_end"):
        blockers.append("chưa cuộn đọc hết bài")
    if not core["entities"] and not work.get("no_entities_confirmed"):
        blockers.append("bài chưa có thực thể: cần xác nhận 'bài không có thực thể'")
    if not core["events"] and not work.get("no_events_confirmed"):
        blockers.append("bài chưa có sự kiện: cần xác nhận 'bài không có sự kiện'")
    if core["events"] and work.get("no_events_confirmed"):
        errors.append("đã xác nhận 'không có sự kiện' nhưng vẫn có sự kiện")
        blockers.append("mâu thuẫn xác nhận 'không có sự kiện'")
    if core["entities"] and work.get("no_entities_confirmed"):
        errors.append("đã xác nhận 'không có thực thể' nhưng vẫn có thực thể")
        blockers.append("mâu thuẫn xác nhận 'không có thực thể'")
    return {
        "errors": errors,
        "warnings": warnings,
        "completion_blockers": blockers,
        "core_sha256": core_sha256(core),
        "warnings_sha256": warnings_sha,
        "arguments_unreviewed": unreviewed,
    }
