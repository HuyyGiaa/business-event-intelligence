"""Fail-closed source registry separating technical access from reuse permission."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from enum import StrEnum
from importlib.resources import files
from typing import Any, Self
from urllib.parse import urlparse


class SourceDisposition(StrEnum):
    """Closed set of operational outcomes from the source-rights audit."""

    FULLTEXT_APPROVED = "FULLTEXT_APPROVED"
    METADATA_ONLY = "METADATA_ONLY"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    UNAVAILABLE = "UNAVAILABLE"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class SourceRecord:
    """Technical and permission evidence for one historical candidate source."""

    source: str
    base_domain: str
    discovery_method: str
    historical_range: str
    categories: tuple[str, ...]
    extraction_feasibility: str
    fulltext_availability: str
    robots_access: str
    rights_scope: str
    permitted_actions: tuple[str, ...]
    rate_limit: str
    sample_quality: str
    disposition: SourceDisposition
    evidence_urls: tuple[str, ...]
    attribution: str | None
    fulltext_filter: str | None = None

    def __post_init__(self) -> None:
        required = {
            "source": self.source,
            "base_domain": self.base_domain,
            "discovery_method": self.discovery_method,
            "rights_scope": self.rights_scope,
            "rate_limit": self.rate_limit,
        }
        empty = [name for name, value in required.items() if not value.strip()]
        if empty:
            raise ValueError("source registry field(s) must not be empty: " + ", ".join(empty))
        if not self.categories or not self.evidence_urls:
            raise ValueError("categories and evidence_urls must not be empty")
        if self.disposition is SourceDisposition.FULLTEXT_APPROVED:
            if not {"collect", "store"}.issubset(self.permitted_actions):
                raise ValueError("full-text approval requires collect and store actions")
            if not self.attribution:
                raise ValueError("full-text approval requires explicit attribution")

    @property
    def approved_for_fulltext(self) -> bool:
        """Whether bounded full text may enter this educational Phase 2 pipeline."""

        return self.disposition is SourceDisposition.FULLTEXT_APPROVED

    @property
    def approved_for_ml(self) -> bool:
        """Whether evidence additionally covers annotation and model training."""

        return self.approved_for_fulltext and {"annotate", "ml"}.issubset(
            self.permitted_actions
        )

    def permits_fulltext_record(self, source: str, original_url: str) -> bool:
        """Enforce the executable part of this source's recorded full-text scope."""

        if not self.approved_for_fulltext or source != self.source:
            return False
        parsed = urlparse(original_url)
        hostname = (parsed.hostname or "").lower()
        base_domain = self.base_domain.lower()
        if hostname != base_domain and not hostname.endswith(f".{base_domain}"):
            return False
        if self.source == "worldbank":
            return "/vi/news/press-release/" in parsed.path.lower()
        return self.fulltext_filter is None

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> Self:
        """Validate a JSON registry object without accepting unknown status strings."""

        try:
            disposition = SourceDisposition(str(value["disposition"]))
        except (KeyError, ValueError) as error:
            raise ValueError("invalid source disposition") from error
        try:
            return cls(
                source=str(value["source"]),
                base_domain=str(value["base_domain"]),
                discovery_method=str(value["discovery_method"]),
                historical_range=str(value["historical_range"]),
                categories=tuple(str(item) for item in value["categories"]),
                extraction_feasibility=str(value["extraction_feasibility"]),
                fulltext_availability=str(value["fulltext_availability"]),
                robots_access=str(value["robots_access"]),
                rights_scope=str(value["rights_scope"]),
                permitted_actions=tuple(str(item) for item in value["permitted_actions"]),
                rate_limit=str(value["rate_limit"]),
                sample_quality=str(value["sample_quality"]),
                disposition=disposition,
                evidence_urls=tuple(str(item) for item in value["evidence_urls"]),
                attribution=(str(value["attribution"]) if value.get("attribution") else None),
                fulltext_filter=(
                    str(value["fulltext_filter"]) if value.get("fulltext_filter") else None
                ),
            )
        except (KeyError, TypeError) as error:
            raise ValueError("invalid source registry record") from error

    def to_json(self) -> str:
        """Serialize deterministically for evidence and tests."""

        payload = asdict(self)
        payload["disposition"] = self.disposition.value
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def load_source_registry() -> tuple[SourceRecord, ...]:
    """Load the versioned registry and reject duplicate source identities."""

    path = files("se363_collectors.historical").joinpath("source_registry.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise TypeError("source registry root must be an array")
    records = tuple(SourceRecord.from_mapping(item) for item in payload)
    names = [record.source for record in records]
    if len(names) != len(set(names)):
        raise ValueError("source registry contains duplicate source names")
    return records
