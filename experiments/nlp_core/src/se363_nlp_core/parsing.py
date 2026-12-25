"""Extraction and validation of a JSON payload from a raw model response.

The parser is deliberately strict about content and lenient only about wrapping:

- ``<think>…</think>`` blocks (Qwen3) and Markdown code fences are removed;
- the first complete JSON object in the remaining text is decoded with ``json.JSONDecoder``;
- nothing is invented: if no object decodes, :class:`ParseError` is raised and the caller
  records a structured-output failure.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from se363_nlp_core.alignment import EntityCandidate
from se363_nlp_core.contracts import ENTITY_LABELS, EVENT_TYPES, FIELDS, Event

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"```(?:json)?")


class ParseError(ValueError):
    """The raw response holds no decodable JSON object of the required shape."""


def extract_json_object(raw: str) -> dict[str, Any]:
    """Return the first JSON object found in ``raw`` after removing think blocks and fences."""
    text = _FENCE.sub("", _THINK.sub("", raw))
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ParseError("no JSON object in response")


@dataclass
class ParsedEntities:
    candidates: list[EntityCandidate] = field(default_factory=list)
    invalid: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ParsedEvents:
    events: list[Event] = field(default_factory=list)
    invalid: list[dict[str, Any]] = field(default_factory=list)


def parse_entities(payload: Mapping[str, Any]) -> ParsedEntities:
    """Validate ``{"entities": [{"text", "label", "field"}]}``; bad items are kept as invalid."""
    items = payload.get("entities")
    if not isinstance(items, list):
        raise ParseError("payload has no 'entities' list")
    result = ParsedEntities()
    for item in items:
        if not isinstance(item, Mapping):
            result.invalid.append({"item": item, "reason": "not an object"})
            continue
        text, label, field_name = item.get("text"), item.get("label"), item.get("field", "clean_content")
        if not isinstance(text, str) or not text.strip():
            result.invalid.append({"item": dict(item), "reason": "missing text"})
        elif label not in ENTITY_LABELS:
            result.invalid.append({"item": dict(item), "reason": "unknown label"})
        else:
            field_value = field_name if field_name in FIELDS else str(field_name)
            result.candidates.append(EntityCandidate(text=text, label=label, field=field_value))
    return result


def parse_events(payload: Mapping[str, Any]) -> ParsedEvents:
    """Validate ``{"events": [{"event_type", "participants", "evidence"}]}``; bad items are invalid."""
    items = payload.get("events")
    if not isinstance(items, list):
        raise ParseError("payload has no 'events' list")
    result = ParsedEvents()
    for item in items:
        if not isinstance(item, Mapping):
            result.invalid.append({"item": item, "reason": "not an object"})
            continue
        event_type = item.get("event_type")
        participants = item.get("participants", [])
        evidence = item.get("evidence", [])
        if isinstance(evidence, str):
            evidence = [evidence]
        if event_type not in EVENT_TYPES:
            result.invalid.append({"item": dict(item), "reason": "unknown event_type"})
        elif not isinstance(participants, list) or not all(isinstance(p, str) for p in participants):
            result.invalid.append({"item": dict(item), "reason": "participants not a list of strings"})
        elif not isinstance(evidence, list) or not evidence or not all(isinstance(e, str) for e in evidence):
            result.invalid.append({"item": dict(item), "reason": "evidence missing or not strings"})
        else:
            result.events.append(
                Event(
                    event_type=event_type,
                    participants=tuple(dict.fromkeys(p.strip() for p in participants if p.strip())),
                    evidence=tuple(e for e in evidence if e.strip()),
                )
            )
    return result
