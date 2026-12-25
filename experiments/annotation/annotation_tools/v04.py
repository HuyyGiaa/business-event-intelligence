"""v0.4-pilot annotation target: Business NER (4 labels) + simplified multi-event extraction.

A v0.4 target record is ``{article_id, entities, events}``:

* entity = ``{field, start, end, text, label}`` with label in COMPANY/PERSON/LOCATION/MONEY,
  zero-based half-open Unicode offsets into the unmodified ``title``/``clean_content``;
* event = ``{event_type, participants, evidence}``: participants are COMPANY mention texts of
  the same article, evidence are verbatim excerpts of the title or content.

Operational metadata (article version, content hash, run provenance, review status, flags) is kept
in a separate manifest entry and never enters the target. Deterministic validation proves only that
records are well formed and grounded; it does not prove the annotations are semantically correct.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from annotation_tools import spans

V04 = "v0.4-pilot"
SCHEMA_V04 = Path(__file__).resolve().parents[1] / "schemas" / "article_annotation_v0.4.schema.json"
LABELS = ("COMPANY", "PERSON", "LOCATION", "MONEY")
EVENT_TYPES = ("earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other")
REMOVED_FIELDS = frozenset({
    "mention_id", "company_id", "canonical_name", "industry", "industry_evidence", "companies",
    "event_id", "trigger", "summary", "role", "event_date", "time_expression", "status", "object",
    "primary_event_id", "target_impacts", "metadata", "span",
})
RUN_KEYS = ("annotation_run_id", "annotator_id", "model_id", "guideline_version", "prompt_version",
            "prompt_sha256", "guideline_sha256")
_EDGE = " \t\n.,;:!?\"'“”‘’()[]{}«»…-–—/"
_HONORIFIC = re.compile(r"^(?:ông|bà|anh|chị|ngài|TS\.?|ThS\.?|GS\.?|PGS\.?|Mr\.?|Mrs\.?|Ms\.?)\s", re.I)
_PERCENT = re.compile(r"%")


@cache
def _schema_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_V04.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _removed_fields(obj: Any, path: str = "") -> list[str]:
    found = []
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if key in REMOVED_FIELDS:
                found.append(f"{path}/{key}" if path else key)
            found += _removed_fields(value, f"{path}/{key}" if path else key)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found += _removed_fields(value, f"{path}/{index}")
    return found


def validate_record(record: Mapping[str, Any], article: Mapping[str, Any] | None) -> tuple[list[str], list[str]]:
    """Return ``(errors, warnings)`` for one v0.4 target record against its source article."""

    errors = [f"removed field present: {p}" for p in _removed_fields(record)]
    errors += [
        f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
        for e in sorted(_schema_validator().iter_errors(record), key=lambda e: list(e.path))
    ]
    if errors:
        return errors, []
    warnings: list[str] = []
    if article is None:
        return [f"article {record['article_id']} not in the dataset snapshot"], []
    if article["article_id"] != record["article_id"]:
        return ["article_id does not match the source article"], []
    seen: dict[tuple[str, int, int], int] = {}
    by_field: dict[str, list[tuple[int, int, int]]] = {"title": [], "clean_content": []}
    for index, entity in enumerate(record["entities"]):
        problem = spans.check(article, entity)
        if problem:
            errors.append(f"entities/{index}: {problem}")
            continue
        key = (entity["field"], entity["start"], entity["end"])
        if key in seen:
            errors.append(f"entities/{index}: duplicate span of entities/{seen[key]}")
            continue
        seen[key] = index
        by_field[entity["field"]].append((entity["start"], entity["end"], index))
        text, label = entity["text"], entity["label"]
        if text[0] in _EDGE or text[-1] in _EDGE:
            if not (label == "MONEY" and text[0] in "$€£¥") and not text.endswith("."):
                warnings.append(f"entities/{index}: span {text!r} starts/ends with whitespace or punctuation")
        if label == "PERSON" and _HONORIFIC.match(text):
            warnings.append(f"entities/{index}: PERSON {text!r} includes a title or honorific")
        if label == "MONEY" and (_PERCENT.search(text) or not re.search(r"\d|một|hai|ba|bốn|năm|mười", text)):
            warnings.append(f"entities/{index}: MONEY {text!r} has no explicit numeral or contains a percentage")
    for field, items in by_field.items():
        items.sort()
        for (s1, e1, i1), (s2, e2, i2) in zip(items, items[1:], strict=False):
            if s2 < e1:
                errors.append(f"entities/{i2}: overlaps entities/{i1} in {field} [{s1},{e1}) / [{s2},{e2})")
    company_texts = {e["text"] for e in record["entities"] if e["label"] == "COMPANY"}
    other_texts = {e["text"]: e["label"] for e in record["entities"] if e["label"] != "COMPANY"}
    for index, event in enumerate(record["events"]):
        for name in event["participants"]:
            if name not in company_texts:
                hint = f" (annotated as {other_texts[name]})" if name in other_texts else ""
                errors.append(f"events/{index}: participant {name!r} is not a COMPANY mention text{hint}")
        for k, excerpt in enumerate(event["evidence"]):
            if excerpt not in article["title"] and excerpt not in article["clean_content"]:
                errors.append(f"events/{index}/evidence/{k}: excerpt not found verbatim: {excerpt[:60]!r}")
            elif len(excerpt) > 600:
                warnings.append(f"events/{index}/evidence/{k}: long excerpt ({len(excerpt)} chars)")
    signatures = Counter(json.dumps([e["event_type"], sorted(e["participants"]), sorted(e["evidence"])],
                                    ensure_ascii=False) for e in record["events"])
    errors += [f"duplicate event {s}" for s, n in signatures.items() if n > 1]
    # heuristic review aid: unlabelled exact occurrences of an already labelled name
    for label in ("COMPANY", "PERSON", "LOCATION"):
        names = {e["text"] for e in record["entities"] if e["label"] == label and len(e["text"]) > 2}
        for name in sorted(names):
            for field in ("title", "clean_content"):
                source = article[field]
                for start in spans.occurrences(source, name):
                    end = start + len(name)
                    if (start > 0 and source[start - 1].isalnum()) or (end < len(source) and source[end].isalnum()):
                        continue
                    if not any(s <= start and end <= e for s, e, _ in by_field[field]) and not any(
                        s < end and start < e for s, e, _ in by_field[field]
                    ):
                        warnings.append(f"unlabelled occurrence of {label} {name!r} in {field}@{start}")
    return errors, warnings


def resolve_draft(draft: Mapping[str, Any], article: Mapping[str, Any]) -> dict:
    """Draft entities use quotes (``field``, ``quote``, ``occurrence``, ``label``); return the target."""

    entities = []
    for item in draft.get("entities", []):
        extra = set(item) - {"field", "quote", "occurrence", "label"}
        if extra:
            raise spans.SpanError(f"unexpected draft entity keys {sorted(extra)}")
        span = spans.resolve(article, item["field"], item["quote"], item.get("occurrence"))
        entities.append({**span, "label": item["label"]})
    entities.sort(key=lambda e: (e["field"] != "title", e["start"], e["end"]))
    events = [{"event_type": e["event_type"], "participants": list(e["participants"]),
               "evidence": list(e["evidence"])} for e in draft.get("events", [])]
    return {"article_id": draft["article_id"], "entities": entities, "events": events}


def build_record(draft: Mapping[str, Any], article: Mapping[str, Any], run: Mapping[str, Any],
                 *, now: datetime | None = None) -> tuple[dict | None, dict | None, dict]:
    """Return ``(target, manifest_entry, outcome)``; target/manifest are ``None`` when rejected."""

    outcome: dict[str, Any] = {"article_id": draft.get("article_id"), "errors": [], "warnings": []}
    unknown = set(draft) - {"article_id", "entities", "events", "review_flags"}
    if unknown:
        outcome["errors"].append(f"unknown draft fields {sorted(unknown)}")
        return None, None, outcome
    try:
        target = resolve_draft(draft, article)
    except (spans.SpanError, KeyError, TypeError) as error:
        outcome["errors"].append(f"draft resolution: {error}")
        return None, None, outcome
    errors, warnings = validate_record(target, article)
    outcome["errors"], outcome["warnings"] = errors, warnings
    if errors:
        return None, None, outcome
    manifest = {
        "article_id": target["article_id"],
        "article_version": article["article_version"],
        "content_hash": article["content_hash"],
        "source": article.get("source"),
        **{k: run.get(k) for k in RUN_KEYS},
        "annotated_at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "review_status": "LLM_PRELABEL_NOT_HUMAN_REVIEWED",
        "review_flags": list(draft.get("review_flags", [])),
        "target_sha256": hashlib.sha256(json.dumps(target, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
    }
    return target, manifest, outcome


def validate_dataset(targets: list[Mapping[str, Any]], manifest: list[Mapping[str, Any]],
                     expected_ids: Iterable[str], articles: Mapping[str, Mapping[str, Any]],
                     preserved: Mapping[str, str] | None = None, root: Path | None = None) -> dict:
    """Dataset-level checks for a completed v0.4 pilot; returns a JSON-serialisable report."""

    expected = set(expected_ids)
    ids = [t.get("article_id") for t in targets]
    counts = Counter(ids)
    report: dict[str, Any] = {
        "expected_articles": len(expected), "records": len(targets),
        "duplicate_ids": sorted(i for i, n in counts.items() if n > 1),
        "missing_ids": sorted(expected - set(ids)), "unexpected_ids": sorted(set(ids) - expected),
        "records_with_errors": {}, "warnings": 0, "manifest_problems": [], "preserved_artifact_problems": [],
    }
    for target in targets:
        errors, warnings = validate_record(target, articles.get(target.get("article_id")))
        report["warnings"] += len(warnings)
        if errors:
            report["records_with_errors"][target.get("article_id")] = errors
    man = {m["article_id"]: m for m in manifest}
    if len(man) != len(manifest):
        report["manifest_problems"].append("duplicate manifest entries")
    for target in targets:
        aid = target.get("article_id")
        entry, article = man.get(aid), articles.get(aid)
        if entry is None or article is None:
            report["manifest_problems"].append(f"{aid}: missing manifest entry or source article")
            continue
        if entry["article_version"] != article["article_version"] or entry["content_hash"] != article["content_hash"]:
            report["manifest_problems"].append(f"{aid}: article_version/content_hash differ from the dataset")
        digest = hashlib.sha256(json.dumps(target, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if entry.get("target_sha256") != digest:
            report["manifest_problems"].append(f"{aid}: target_sha256 mismatch")
    if preserved is not None:
        for rel, digest in preserved.items():
            path = (root or Path(".")) / rel
            if not path.exists():
                report["preserved_artifact_problems"].append(f"missing: {rel}")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                report["preserved_artifact_problems"].append(f"changed: {rel}")
        report["preserved_artifacts_checked"] = len(preserved)
    report["passed"] = not (report["duplicate_ids"] or report["missing_ids"] or report["unexpected_ids"]
                            or report["records_with_errors"] or report["manifest_problems"]
                            or report["preserved_artifact_problems"])
    return report


def copy_record(record: Mapping[str, Any]) -> dict:
    return copy.deepcopy(dict(record))
