"""Bounded landing commit and durable checkpoint operations for one campaign task."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from jsonschema import ValidationError

from se363_collectors.bronze import validate_bronze

from .manifest import ObjectRef, ShardManifest
from .registry import load_source_registry
from .storage import ObjectStore

_PATH_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")


@dataclass(frozen=True)
class CampaignConfig:
    """Fixed identity, date bounds and cutoff for one finite source task."""

    source: str
    run_id: str
    date_from: str
    date_to: str
    historical_cutoff: str
    collector_version: str

    def __post_init__(self) -> None:
        if not _PATH_SEGMENT.fullmatch(self.source) or not _PATH_SEGMENT.fullmatch(self.run_id):
            raise ValueError("source and run_id must be safe lowercase path segments")
        start = date.fromisoformat(self.date_from)
        end = date.fromisoformat(self.date_to)
        if start > end:
            raise ValueError("date_from must not be after date_to")
        cutoff = datetime.fromisoformat(self.historical_cutoff)
        if cutoff.utcoffset() is None:
            raise ValueError("historical_cutoff must include a timezone offset")
        if not self.collector_version.strip():
            raise ValueError("collector_version must not be empty")


def commit_jsonl_shard(
    store: ObjectStore,
    config: CampaignConfig,
    payload: bytes,
    *,
    part_number: int,
) -> ShardManifest:
    """Validate, upload/read back, then publish a COMPLETE one-part manifest."""

    if part_number <= 0:
        raise ValueError("part_number must be positive")
    source_record = next(
        (item for item in load_source_registry() if item.source == config.source), None
    )
    if source_record is None or not source_record.approved_for_fulltext:
        raise PermissionError(f"{config.source} is not approved for full-text landing")
    lines = payload.splitlines()
    if not lines:
        raise ValueError("JSONL shard must not be empty")
    cutoff = datetime.fromisoformat(config.historical_cutoff)
    start = date.fromisoformat(config.date_from)
    end = date.fromisoformat(config.date_to)
    for line_number, line in enumerate(lines, start=1):
        _validate_landing_line(
            line,
            source_record,
            cutoff,
            start,
            end,
            line_number,
        )

    prefix = f"landing/{config.source}/{config.run_id}"
    part_name = f"part-{part_number:05d}.jsonl"
    part_key = f"{prefix}/{part_name}"
    manifest_key = f"{prefix}/manifest.json"
    reference = ObjectRef.from_bytes(part_key, payload, len(lines))
    manifest = ShardManifest(
        run_id=config.run_id,
        source=config.source,
        historical_cutoff=config.historical_cutoff,
        date_from=config.date_from,
        date_to=config.date_to,
        objects=(reference,),
        collector_version=config.collector_version,
        schema_version="1.0.0",
        rights_reference=f"registry:{config.source}",
    )

    if store.exists(manifest_key):
        existing = ShardManifest.from_json(store.get_bytes(manifest_key).decode())
        if existing != manifest:
            raise FileExistsError(f"completed manifest already differs: {manifest_key}")
        if store.get_bytes(part_key) != payload:
            raise FileExistsError(f"completed shard already differs: {part_key}")
        _write_completion_checkpoint(store, config, part_name, manifest_key)
        return existing

    store.put_bytes(part_key, payload, if_absent=True)
    if store.get_bytes(part_key) != payload:
        raise RuntimeError(f"uploaded shard readback differs: {part_key}")
    store.put_bytes(manifest_key, (manifest.to_json() + "\n").encode(), if_absent=True)
    _write_completion_checkpoint(store, config, part_name, manifest_key)
    return manifest


def checkpoint_key(source: str, run_id: str) -> str:
    """Return the source/run-isolated durable checkpoint key."""

    if not _PATH_SEGMENT.fullmatch(source) or not _PATH_SEGMENT.fullmatch(run_id):
        raise ValueError("source and run_id must be safe lowercase path segments")
    return f"checkpoints/{source}/{run_id}/state.json"


def save_checkpoint(
    store: ObjectStore, source: str, run_id: str, state: Mapping[str, Any]
) -> None:
    """Replace only this task's checkpoint with canonical JSON bytes."""

    payload = (
        json.dumps(dict(state), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    store.put_bytes(checkpoint_key(source, run_id), payload, if_absent=False)


def load_checkpoint(store: ObjectStore, source: str, run_id: str) -> dict[str, Any] | None:
    """Read one task checkpoint, returning None before the first durable state."""

    key = checkpoint_key(source, run_id)
    if not store.exists(key):
        return None
    value = json.loads(store.get_bytes(key))
    if not isinstance(value, dict):
        raise TypeError(f"checkpoint must be an object: {key}")
    return value


def validate_task_count(tasks: Sequence[Mapping[str, Any]]) -> int:
    """Enforce the campaign-wide Kubernetes task ceiling."""

    if not tasks:
        raise ValueError("campaign requires at least one task")
    if len(tasks) > 5:
        raise ValueError("campaign task maximum is 5")
    identities = [
        (
            str(task.get("source", "")),
            str(task.get("run_id", "")),
            str(task.get("date_from", "")),
            str(task.get("date_to", "")),
        )
        for task in tasks
    ]
    if len(identities) != len(set(identities)):
        raise ValueError("campaign contains a duplicate source/run/date range")
    return len(tasks)


def campaign_task_from_index(
    tasks: Sequence[Mapping[str, Any]], index: int
) -> dict[str, Any]:
    """Map a Kubernetes completion index to one stable task definition."""

    validate_task_count(tasks)
    if index < 0 or index >= len(tasks):
        raise IndexError(f"task index {index} is outside the fixed campaign mapping")
    return dict(tasks[index])


def _write_completion_checkpoint(
    store: ObjectStore, config: CampaignConfig, part_name: str, manifest_key: str
) -> None:
    save_checkpoint(
        store,
        config.source,
        config.run_id,
        {
            "completed_parts": [part_name],
            "historical_cutoff": config.historical_cutoff,
            "manifest_key": manifest_key,
            "run_id": config.run_id,
            "source": config.source,
            "status": "COMPLETE",
        },
    )


def _validate_landing_line(
    line: bytes,
    source_record: Any,
    cutoff: datetime,
    start: date,
    end: date,
    line_number: int,
) -> None:
    try:
        record = json.loads(line)
        if not isinstance(record, dict):
            raise TypeError("record must be an object")
        validate_bronze(record)
    except (TypeError, ValueError, json.JSONDecodeError, ValidationError) as error:
        raise ValueError(f"invalid Bronze record at line {line_number}") from error
    if record["source"] != source_record.source:
        raise ValueError(f"record source differs from task source at line {line_number}")
    if not source_record.permits_fulltext_record(
        str(record["source"]), str(record["original_url"])
    ):
        raise ValueError(f"record provenance is outside approved full-text scope at line {line_number}")
    published = _parse_publication_timestamp(str(record["published_at_raw"]))
    if published is None or published.utcoffset() is None:
        raise ValueError(f"published_at is missing or ambiguous at line {line_number}")
    if published >= cutoff:
        raise ValueError(f"published_at must be before historical_cutoff at line {line_number}")
    publication_date = published.astimezone(cutoff.tzinfo).date()
    if not start <= publication_date <= end:
        raise ValueError(f"published_at is outside task date range at line {line_number}")


def _parse_publication_timestamp(value: str) -> datetime | None:
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        try:
            return parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
