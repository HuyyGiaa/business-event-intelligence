"""Deterministic, fail-closed merge of COMPLETE P0 JSONL shard manifests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from dateutil.parser import isoparse
from jsonschema import ValidationError

from se363_collectors.bronze import validate_bronze

from .manifest import BatchManifest, ObjectRef, ShardManifest
from .registry import load_source_registry
from .storage import ObjectStore


class IntegrityError(RuntimeError):
    """Raised before commit when a manifest and its immutable object disagree."""


class MergeConflict(RuntimeError):
    """Raised when one ingestion identity has more than one valid payload."""


def merge_completed_shards(
    store: ObjectStore,
    manifests: Sequence[ShardManifest],
    *,
    batch_id: str,
) -> BatchManifest:
    """Verify, validate and atomically publish one deterministic merged batch."""

    if not batch_id or "/" in batch_id:
        raise ValueError("batch_id must be a nonempty path segment")
    if not manifests:
        raise ValueError("at least one COMPLETE shard manifest is required")
    cutoffs = {manifest.historical_cutoff for manifest in manifests}
    if len(cutoffs) != 1:
        raise ValueError("all shard manifests must use the same historical_cutoff")
    cutoff_text = next(iter(cutoffs))
    cutoff = isoparse(cutoff_text)
    if cutoff.utcoffset() is None:
        raise ValueError("historical_cutoff must be timezone-aware")

    accepted: dict[str, tuple[bytes, dict[str, Any]]] = {}
    rejected: list[dict[str, Any]] = []
    duplicate_records = 0
    input_records = 0
    registry = {item.source: item for item in load_source_registry()}

    for manifest in sorted(manifests, key=lambda item: (item.source, item.run_id)):
        source_record = registry.get(manifest.source)
        if source_record is None or not source_record.approved_for_fulltext:
            raise IntegrityError(f"source is not approved for full text: {manifest.source}")
        if manifest.rights_reference != f"registry:{manifest.source}":
            raise IntegrityError(f"invalid rights reference for {manifest.source}")
        expected_prefix = f"landing/{manifest.source}/{manifest.run_id}/"
        start = date.fromisoformat(manifest.date_from)
        end = date.fromisoformat(manifest.date_to)
        for reference in sorted(manifest.objects, key=lambda item: item.key):
            if not reference.key.startswith(expected_prefix):
                raise IntegrityError(f"object key is outside manifest source/run: {reference.key}")
            payload = store.get_bytes(reference.key)
            _verify_object(reference, payload)
            lines = payload.splitlines()
            if len(lines) != reference.records:
                raise IntegrityError(
                    f"record count mismatch for {reference.key}: "
                    f"manifest={reference.records} actual={len(lines)}"
                )
            input_records += len(lines)
            for line_number, line in enumerate(lines, start=1):
                record, reason = _validated_record(
                    line, cutoff, start, end, source_record
                )
                if reason:
                    rejected.append(
                        {
                            "line_number": line_number,
                            "object_key": reference.key,
                            "reason": reason,
                            "run_id": manifest.run_id,
                            "source": manifest.source,
                        }
                    )
                    continue
                assert record is not None
                canonical = _canonical_record(record)
                ingestion_id = str(record["ingestion_id"])
                existing = accepted.get(ingestion_id)
                if existing is not None:
                    if existing[0] != canonical:
                        raise MergeConflict(
                            f"conflicting valid payloads for ingestion_id {ingestion_id}"
                        )
                    duplicate_records += 1
                    continue
                accepted[ingestion_id] = (canonical, record)

    merged_bytes = b"".join(accepted[key][0] + b"\n" for key in sorted(accepted))
    rejected_bytes = b"".join(
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        + b"\n"
        for item in sorted(
            rejected,
            key=lambda item: (
                item["source"],
                item["run_id"],
                item["object_key"],
                item["line_number"],
            ),
        )
    )
    prefix = f"merged/{batch_id}"
    article_ref = ObjectRef.from_bytes(
        f"{prefix}/articles.jsonl", merged_bytes, len(accepted)
    )
    rejection_ref = ObjectRef.from_bytes(
        f"{prefix}/rejected.jsonl", rejected_bytes, len(rejected)
    )
    output_refs = (article_ref, rejection_ref)
    result = BatchManifest(
        batch_id=batch_id,
        historical_cutoff=cutoff_text,
        input_manifests=tuple(
            f"landing/{item.source}/{item.run_id}/manifest.json"
            for item in sorted(manifests, key=lambda value: (value.source, value.run_id))
        ),
        output_objects=output_refs,
        input_records=input_records,
        valid_records=len(accepted),
        rejected_records=len(rejected),
        duplicate_records=duplicate_records,
    )

    _put_immutable(store, article_ref.key, merged_bytes)
    _put_immutable(store, rejection_ref.key, rejected_bytes)
    _put_immutable(store, f"{prefix}/manifest.json", (result.to_json() + "\n").encode())
    return result


def _verify_object(reference: ObjectRef, payload: bytes) -> None:
    if len(payload) != reference.bytes:
        raise IntegrityError(f"byte count mismatch for {reference.key}")
    if hashlib.sha256(payload).hexdigest() != reference.sha256:
        raise IntegrityError(f"checksum mismatch for {reference.key}")


def _validated_record(
    line: bytes,
    cutoff: datetime,
    start: date,
    end: date,
    source_record: Any,
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        value = json.loads(line)
        if not isinstance(value, dict):
            raise TypeError("Bronze line must be an object")
        validate_bronze(value)
    except (TypeError, ValueError, json.JSONDecodeError, ValidationError):
        return None, "Bronze contract validation failed"
    if not source_record.permits_fulltext_record(
        str(value["source"]), str(value["original_url"])
    ):
        raise IntegrityError("record source or provenance is outside manifest rights scope")
    try:
        published = _publication_timestamp(str(value["published_at_raw"]))
    except (TypeError, ValueError):
        return None, "published_at is missing or ambiguous"
    if published.utcoffset() is None:
        return None, "published_at is missing or ambiguous"
    if published >= cutoff:
        return None, "published_at is not before historical_cutoff"
    if not start <= published.astimezone(cutoff.tzinfo).date() <= end:
        return None, "published_at is outside manifest date range"
    return value, None


def _publication_timestamp(value: str) -> datetime:
    text = value.strip()
    if not text:
        raise ValueError("publication timestamp is empty")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return parsedate_to_datetime(text)


def _canonical_record(record: dict[str, Any]) -> bytes:
    return json.dumps(
        record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def _put_immutable(store: ObjectStore, key: str, value: bytes) -> None:
    try:
        store.put_bytes(key, value, if_absent=True)
    except FileExistsError as error:
        raise MergeConflict(f"immutable output conflict at {key}") from error
