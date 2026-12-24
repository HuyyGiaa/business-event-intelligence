"""Structural (JSON Schema 2020-12) and semantic validation of annotation records.

``validate_article_record`` returns hard errors (the record is rejected) and warnings
(heuristic review flags such as a regulator labelled as COMPANY). Exact span validity
does not prove semantic correctness: warnings feed the human review queue, they do not
replace it. The schema is chosen by ``metadata.guideline_version``: ``v0.3-pilot`` records use
the A/B-only schema (no ``target_impacts``); ``v0.1-pilot``/``v0.2-pilot`` records use the legacy
schema and their original rules, so preserved pilots validate exactly as before. v0.3 keeps the
explicit A exclusions as errors but reports boundary/date heuristics as review warnings.
``validate_pair_record`` covers the Experiment D pair format, which is
inactive since v0.2 (D removed from the research scope) and kept only for reference.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from annotation_tools import spans

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"
ARTICLE_SCHEMA = "article_annotation.schema.json"  # legacy: v0.1-pilot / v0.2-pilot (with C)
ARTICLE_SCHEMA_V03 = "article_annotation_v0.3.schema.json"  # v0.3-pilot: A/B only
PAIR_SCHEMA = "event_matching_annotation.schema.json"

# Names the guideline explicitly excludes from COMPANY (regulators / public institutions).
NON_COMPANY_NAMES = re.compile(
    r"^(?:Ngân hàng Nhà nước(?: Việt Nam)?|NHNN|Ngân hàng Thế giới|World Bank|WB|IMF|ADB|"
    r"Ngân hàng Phát triển Châu Á|Bộ .+|Ủy ban .+|Uỷ ban .+|Chính phủ|Quốc hội|Cục .+|"
    r"Tổng cục .+|Sở .+|Kho bạc Nhà nước|Ngân hàng Trung ương .+|Fed|Cục Dự trữ Liên bang.*|"
    r"VCCI|Liên đoàn Thương mại và Công nghiệp Việt Nam|Hiệp hội .+)$"
)
_EDGE_PUNCT = " \t\n.,;:!?\"'“”‘’()[]{}«»…-–—"

V02 = "v0.2-pilot"
V03 = "v0.3-pilot"
# v0.2: generic descriptors / role words must stay outside the span ("Doanh nghiệp FPT" -> FPT).
_GENERIC_PREFIX = re.compile(
    r"^(?:[Dd]oanh nghiệp|[Hh]ãng|[Tt]hương hiệu|[Cc]huỗi|[Nn]hà sản xuất|[Nn]hà phân phối|"
    r"công ty|tập đoàn|ngân hàng|ông|bà|cổ phiếu|mã)\s"
)
# v0.2: "Công ty X" keeps the prefix only when presented as a legal name.
_DESCRIPTIVE_CONG_TY = re.compile(
    r"^Công ty\s(?!(?:[Cc]ổ phần|CP|TNHH|TMCP|[Hh]ợp danh|[Tt]ài chính|[Cc]hứng khoán|"
    r"[Đđ]iện lực|[Qq]uản lý)\b)"
)
_REPORTING_CUTOFF = re.compile(r"(?i)tính đến|đến hết|lũy kế|luỹ kế|cuối kỳ|từ đầu năm")
_RELATIVE_DATE = re.compile(r"(?i)hôm nay|hôm qua|sáng nay|chiều nay|tối nay|tối qua|đêm qua")


@cache
def _validator(name: str) -> Draft202012Validator:
    resources = []
    for schema_name in (ARTICLE_SCHEMA, ARTICLE_SCHEMA_V03, PAIR_SCHEMA):
        schema = json.loads((SCHEMA_DIR / schema_name).read_text(encoding="utf-8"))
        resources.append((schema["$id"], Resource.from_contents(schema)))
    registry = Registry().with_resources(resources)
    schema = json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(
        schema, registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def article_schema_for(record: Any) -> str:
    """Version-specific schema: v0.3 records use the A/B schema, older ones the legacy schema."""

    metadata = record.get("metadata") if isinstance(record, Mapping) else None
    version = metadata.get("guideline_version") if isinstance(metadata, Mapping) else None
    return ARTICLE_SCHEMA_V03 if version == V03 else ARTICLE_SCHEMA


def schema_errors(record: Any, name: str = ARTICLE_SCHEMA) -> list[str]:
    """JSON Schema violations as ``path: message`` strings."""

    return [
        f"{'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
        for error in sorted(_validator(name).iter_errors(record), key=lambda e: list(e.path))
    ]


def _iter_spans(record: Mapping[str, Any]) -> Iterable[tuple[str, Mapping[str, Any]]]:
    for entity in record["entities"]:
        yield f"entities/{entity['mention_id']}/span", entity["span"]
    for company in record["companies"]:
        for index, span in enumerate(company["industry_evidence"]):
            yield f"companies/{company['company_id']}/industry_evidence/{index}", span
    for event in record["events"]:
        yield f"events/{event['event_id']}/trigger", event["trigger"]
        for index, span in enumerate(event["evidence"]):
            yield f"events/{event['event_id']}/evidence/{index}", span
    for impact in record.get("target_impacts", []):
        for index, span in enumerate(impact["evidence"]):
            yield f"target_impacts/{impact['company_id']}/evidence/{index}", span


def _duplicates(values: Iterable[str]) -> list[str]:
    return sorted(value for value, count in Counter(values).items() if count > 1)


def validate_article_record(
    record: Mapping[str, Any], article: Mapping[str, Any] | None
) -> tuple[list[str], list[str]]:
    """Validate one article annotation against the schema and its Silver source row."""

    errors = schema_errors(record, article_schema_for(record))
    if errors:
        return errors, []
    warnings: list[str] = []
    if article is None:
        return [f"article_id {record['article_id']} not in snapshot"], []
    if record["article_version"] != article["article_version"]:
        errors.append("article_version differs from snapshot")
    if record["content_hash"] != article["content_hash"]:
        errors.append("content_hash differs from snapshot")

    for path, span in _iter_spans(record):
        if (problem := spans.check(article, span)) is not None:
            errors.append(f"{path}: {problem}")

    mention_ids = [e["mention_id"] for e in record["entities"]]
    company_ids = [c["company_id"] for c in record["companies"]]
    event_ids = [e["event_id"] for e in record["events"]]
    for name, values in (("mention_id", mention_ids), ("company_id", company_ids),
                         ("event_id", event_ids)):
        if dup := _duplicates(values):
            errors.append(f"duplicate {name}: {dup}")
    known_companies, known_events = set(company_ids), set(event_ids)

    mentioned = set()
    by_field: dict[str, list[tuple[int, int, str]]] = {}
    for entity in record["entities"]:
        span = entity["span"]
        if entity["company_id"] not in known_companies:
            errors.append(f"entity {entity['mention_id']} references unknown {entity['company_id']}")
        mentioned.add(entity["company_id"])
        text = span["text"]
        legal_abbreviation = re.search(r"\b(?:Corp|Inc|Co|Ltd|JSC|Plc|Bhd|Corp\.,? Ltd)\.$", text)
        balanced_parens = text.endswith(")") and text.count("(") == text.count(")") > 0
        bad_start = text[0] in _EDGE_PUNCT
        bad_end = text[-1] in _EDGE_PUNCT and not (legal_abbreviation or balanced_parens)
        if bad_start or bad_end:
            errors.append(f"entity {entity['mention_id']} has edge whitespace/punctuation: {text!r}")
        if NON_COMPANY_NAMES.match(text) and record["metadata"]["guideline_version"] != V02:
            warnings.append(f"entity {entity['mention_id']} looks like a regulator/public body: {text!r}")
        by_field.setdefault(span["field"], []).append((span["start"], span["end"], entity["mention_id"]))
    for field, items in by_field.items():
        items.sort()
        reach_end, reach_id = -1, None
        for start, end, mention in items:
            if start < reach_end:
                errors.append(f"overlapping NER spans in {field}: {reach_id} and {mention}")
            if end > reach_end:
                reach_end, reach_id = end, mention
    for company in record["companies"]:
        if company["company_id"] not in mentioned:
            errors.append(f"company {company['company_id']} has no mention")
        if company["industry"] not in ("unknown",) and not company["industry_evidence"]:
            warnings.append(
                f"company {company['company_id']} industry {company['industry']} without evidence"
            )

    for event in record["events"]:
        pairs = [(p["company_id"], p["role"]) for p in event["participants"]]
        if dup := _duplicates(f"{c}:{r}" for c, r in pairs):
            errors.append(f"event {event['event_id']} duplicate participant/role {dup}")
        for company_id, _role in pairs:
            if company_id not in known_companies:
                errors.append(f"event {event['event_id']} participant {company_id} unknown")
        if event["event_date"] is not None:
            try:
                date.fromisoformat(event["event_date"])
            except ValueError:
                errors.append(f"event {event['event_id']} invalid event_date {event['event_date']!r}")

    primary = record["primary_event_id"]
    if (primary is None) != (not record["events"]):
        errors.append("primary_event_id must be null iff events is empty")
    if primary is not None and primary not in known_events:
        errors.append(f"primary_event_id {primary} not an event")

    impacts = record.get("target_impacts", [])  # absent in v0.3 (C out of scope)
    if not record["events"] and impacts:
        errors.append("target_impacts must be empty when events is empty")
    if dup := _duplicates(i["company_id"] for i in impacts):
        errors.append(f"more than one impact record per company: {dup}")
    for impact in impacts:
        if impact["company_id"] not in known_companies:
            errors.append(f"impact target {impact['company_id']} unknown")
        for event_id in impact["event_ids"]:
            if event_id not in known_events:
                errors.append(f"impact {impact['company_id']} references unknown {event_id}")
        if impact["status"] == "NEEDS_REVIEW":
            warnings.append(f"impact {impact['company_id']} NEEDS_REVIEW")
    version = record["metadata"]["guideline_version"]
    if version in (V02, V03) and not errors:
        strict = version == V02  # v0.2 behaviour is frozen; v0.3 turns heuristics into warnings
        _check_provenance(record, errors)
        _check_company_mentions(record, article, errors, warnings, strict=strict)
        _check_event_dates(record, errors, warnings, strict=strict)
        if version == V02:
            _check_v02_impacts(record, errors, warnings)
    return errors, warnings


def _date_mentions(value: str) -> list[str]:
    """Surface forms that would explicitly state an ISO date's day and month in Vietnamese."""

    day, month = date.fromisoformat(value).day, date.fromisoformat(value).month
    forms = []
    for d in {str(day), f"{day:02d}"}:
        for m in {str(month), f"{month:02d}"}:
            forms += [f"{d}/{m}", f"{d}-{m}", f"{d}.{m}"]
        forms.append(f"ngày {d} tháng {month}")
    return forms


def _check_provenance(record: Mapping[str, Any], errors: list[str]) -> None:
    metadata = record["metadata"]
    if metadata["model_id"] is not None and metadata["prompt_sha256"] is None:
        errors.append(f"{metadata['guideline_version']} model run requires prompt_sha256 (fixed prompt)")


def _check_company_mentions(
    record: Mapping[str, Any], article: Mapping[str, Any], errors: list[str], warnings: list[str],
    *, strict: bool,
) -> None:
    """A: explicit exclusions are errors; boundary heuristics are errors only in frozen v0.2."""

    for entity in record["entities"]:
        text, mention = entity["span"]["text"], entity["mention_id"]
        if NON_COMPANY_NAMES.match(text):
            errors.append(f"entity {mention} is a regulator/public body/association: {text!r}")
        if _GENERIC_PREFIX.match(text):
            (errors if strict else warnings).append(
                f"entity {mention} includes a generic descriptor or role word: {text!r}")
        elif _DESCRIPTIVE_CONG_TY.match(text):
            warnings.append(f"entity {mention} keeps 'Công ty' without a legal form: {text!r}")
    labelled_forms = {e["span"]["text"] for e in record["entities"]}
    covered = {(e["span"]["field"], e["span"]["start"]) for e in record["entities"]}
    covered_ranges = [(e["span"]["field"], e["span"]["start"], e["span"]["end"]) for e in record["entities"]]
    for form in sorted(labelled_forms):
        for field in spans.FIELDS:
            for start in spans.occurrences(article[field], form):
                inside = any(f == field and s <= start < e for f, s, e in covered_ranges)
                if (field, start) not in covered and not inside:
                    context = article[field][max(0, start - 25):start + len(form) + 10].replace("\n", " ")
                    warnings.append(f"unlabelled occurrence of {form!r} in {field}@{start}: …{context}…")



def _check_event_dates(
    record: Mapping[str, Any], errors: list[str], warnings: list[str], *, strict: bool
) -> None:
    """B: heuristic date support check (day/month surface forms); v0.3 only warns (R12)."""

    for event in record["events"]:
        if event["event_date"] is None:
            continue
        texts = [event["trigger"]["text"], *(s["text"] for s in event["evidence"])]
        if event["time_expression"]:
            texts.append(event["time_expression"])
            if _REPORTING_CUTOFF.search(event["time_expression"]):
                (errors if strict else warnings).append(
                    f"event {event['event_id']} uses a reporting cut-off as event_date")
        joined = " ".join(texts)
        if not any(form in joined for form in _date_mentions(event["event_date"])):
            if event["time_expression"] and _RELATIVE_DATE.search(event["time_expression"]):
                warnings.append(f"event {event['event_id']} event_date resolved from a relative date")
            else:
                (errors if strict else warnings).append(
                    f"event {event['event_id']} event_date {event['event_date']} not stated in evidence"
                )


def _check_v02_impacts(record: Mapping[str, Any], errors: list[str], warnings: list[str]) -> None:
    """C (v0.2 only, inactive since v0.3): plans alone do not establish realized effects."""

    events = {e["event_id"]: e for e in record["events"]}
    for impact in record["target_impacts"]:
        referenced = [events[i] for i in impact["event_ids"] if i in events]
        participants = {p["company_id"] for e in referenced for p in e["participants"]}
        if impact["company_id"] not in participants:
            warnings.append(f"impact {impact['company_id']} target is not a participant of its events")
        if impact["status"] != "LABELED":
            continue
        only_plans = referenced and all(e["status"] in ("planned", "announced") for e in referenced)
        if only_plans and impact["effect_timing"] == "realized":
            errors.append(f"impact {impact['company_id']} realized effect from planned/announced events only")
        if impact["effect_timing"] == "expected":
            warnings.append(
                f"impact {impact['company_id']} expected effect needs explicit directional evidence"
            )


def pair_id(left: Mapping[str, Any], right: Mapping[str, Any], run_id: str) -> str:
    """Deterministic pair ID: SHA-256 of the run ID and the canonically ordered endpoints."""

    keys = sorted(f"{e['article_id']}:{e['article_version']}:{e['event_id']}" for e in (left, right))
    return hashlib.sha256(f"{run_id}|{keys[0]}|{keys[1]}".encode()).hexdigest()


def _endpoint_key(endpoint: Mapping[str, Any]) -> tuple[str, int, int]:
    return endpoint["article_id"], endpoint["article_version"], int(endpoint["event_id"][1:])


def validate_pair_record(
    record: Mapping[str, Any],
    annotations: Mapping[tuple[str, int], Mapping[str, Any]] | None = None,
    articles: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    """Validate an event-matching pair; endpoints are checked when annotations are given."""

    errors = schema_errors(record, PAIR_SCHEMA)
    if errors:
        return errors
    left, right = record["left"], record["right"]
    if _endpoint_key(left) == _endpoint_key(right):
        errors.append("self-pair")
    elif _endpoint_key(left) > _endpoint_key(right):
        errors.append("endpoints not in canonical order (left must sort before right)")
    if record["pair_id"] != pair_id(left, right, record["article_annotation_run_id"]):
        errors.append("pair_id does not match the deterministic derivation")
    for side, endpoint, evidence in (("left", left, record["left_evidence"]),
                                     ("right", right, record["right_evidence"])):
        if annotations is not None:
            annotation = annotations.get((endpoint["article_id"], endpoint["article_version"]))
            if annotation is None:
                errors.append(f"{side} article annotation not found")
            elif annotation["metadata"]["annotation_run_id"] != record["article_annotation_run_id"]:
                errors.append(f"{side} annotation is from another run")
            elif endpoint["event_id"] not in {e["event_id"] for e in annotation["events"]}:
                errors.append(f"{side} event {endpoint['event_id']} not in article annotation")
        if articles is not None:
            article = articles.get(endpoint["article_id"])
            for index, span in enumerate(evidence):
                if article is None or (problem := spans.check(article, span)) is not None:
                    errors.append(f"{side}_evidence/{index}: {problem if article else 'no article'}")
    return errors


def find_duplicate_pairs(records: Iterable[Mapping[str, Any]]) -> list[str]:
    """Pair IDs that occur more than once (reversed duplicates collapse to one ID)."""

    return _duplicates(record["pair_id"] for record in records)
