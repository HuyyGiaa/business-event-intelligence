"""Preparation and validation of P0 Bronze-compatible collector observations."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from jsonschema import FormatChecker, validators
from referencing import Registry, Resource

from se363_contracts.semantics import article_id_for, content_hash_for

from .models import DiscoveredArticle, ExtractedArticle

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BRONZE_SCHEMA_PATH = (
    REPOSITORY_ROOT / "contracts/medallion/bronze.news_articles.schema.json"
)


@dataclass(frozen=True)
class PreparedObservation:
    article_id: str
    content_hash: str
    record: dict[str, Any]


def build_bronze_observation(
    *,
    discovered: DiscoveredArticle,
    extracted: ExtractedArticle,
    ingestion_id: str,
    collected_at: datetime,
    collector_version: str = "0.1.0",
) -> PreparedObservation:
    if collected_at.utcoffset() is None:
        raise ValueError("collected_at must be timezone-aware")
    collected_iso = _utc_iso(collected_at)
    article_id = article_id_for(discovered.source, discovered.url)
    content_hash = content_hash_for(extracted.title, extracted.content)
    record = {
        "ingestion_id": ingestion_id,
        "source": discovered.source,
        "source_item_id": discovered.source_item_id,
        "original_url": discovered.url,
        "raw_title": extracted.title,
        "raw_content": extracted.content,
        "raw_html": None,
        "raw_object_uri": None,
        "published_at_raw": discovered.published_at_raw,
        "collected_at": collected_iso,
        "content_hash": content_hash,
        "collector_version": collector_version,
        "schema_version": "1.0.0",
        "ingestion_timestamp": collected_iso,
    }
    validate_bronze(record)
    return PreparedObservation(
        article_id=article_id, content_hash=content_hash, record=record
    )


def validate_bronze(record: Mapping[str, Any]) -> None:
    validate_contract(BRONZE_SCHEMA_PATH, record)


def validate_contract(schema_path: Path, record: Mapping[str, Any]) -> None:
    with schema_path.open(encoding="utf-8") as handle:
        schema = json.load(handle)
    validator_class = validators.validator_for(schema)
    validator_class.check_schema(schema)
    validator = validator_class(
        schema,
        registry=Registry(retrieve=_retrieve_schema),
        format_checker=FormatChecker(),
    )
    validator.validate(dict(record))


def _retrieve_schema(uri: str) -> Resource:
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        path = Path(unquote(parsed.path))
    elif parsed.scheme == "https" and parsed.netloc == "se363.local":
        path = REPOSITORY_ROOT / parsed.path.lstrip("/")
    else:
        raise ValueError(f"unsupported schema URI: {uri}")
    with path.open(encoding="utf-8") as handle:
        return Resource.from_contents(json.load(handle))


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
