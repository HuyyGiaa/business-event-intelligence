"""Versioned completion manifests for immutable landing shards and merged batches."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Self

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ObjectRef:
    """Integrity evidence for one object committed before its manifest."""

    key: str
    sha256: str
    bytes: int
    records: int

    def __post_init__(self) -> None:
        if not self.key or self.key.startswith("/") or "://" in self.key:
            raise ValueError("object key must be a nonempty bucket-relative key")
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("object sha256 must be 64 lowercase hex characters")
        if self.bytes < 0 or self.records < 0:
            raise ValueError("object byte and record counts must be nonnegative")

    @classmethod
    def from_bytes(cls, key: str, value: bytes, records: int) -> Self:
        """Build an exact reference from bytes already ready for upload."""

        return cls(
            key=key,
            sha256=hashlib.sha256(value).hexdigest(),
            bytes=len(value),
            records=records,
        )

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> Self:
        return cls(
            key=str(value["key"]),
            sha256=str(value["sha256"]),
            bytes=int(value["bytes"]),
            records=int(value["records"]),
        )


@dataclass(frozen=True)
class ShardManifest:
    """A COMPLETE source/run shard set eligible for bounded merge."""

    run_id: str
    source: str
    historical_cutoff: str
    date_from: str
    date_to: str
    objects: tuple[ObjectRef, ...]
    collector_version: str
    schema_version: str
    rights_reference: str
    status: str = "COMPLETE"

    def __post_init__(self) -> None:
        if self.status != "COMPLETE":
            raise ValueError("shard manifest status must be COMPLETE")
        if not self.objects:
            raise ValueError("shard manifest must reference at least one object")
        _aware_datetime(self.historical_cutoff, "historical_cutoff")
        if len({item.key for item in self.objects}) != len(self.objects):
            raise ValueError("shard manifest contains duplicate object keys")
        try:
            start = date.fromisoformat(self.date_from)
        except ValueError as error:
            raise ValueError("date_from must be ISO 8601") from error
        try:
            end = date.fromisoformat(self.date_to)
        except ValueError as error:
            raise ValueError("date_to must be ISO 8601") from error
        if start > end:
            raise ValueError("date_from must not be after date_to")
        for name in (
            "run_id",
            "source",
            "date_from",
            "date_to",
            "collector_version",
            "schema_version",
            "rights_reference",
        ):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} must not be empty")

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, value: str) -> Self:
        try:
            payload = json.loads(value)
            return cls(
                run_id=str(payload["run_id"]),
                source=str(payload["source"]),
                historical_cutoff=str(payload["historical_cutoff"]),
                date_from=str(payload["date_from"]),
                date_to=str(payload["date_to"]),
                objects=tuple(ObjectRef.from_mapping(item) for item in payload["objects"]),
                collector_version=str(payload["collector_version"]),
                schema_version=str(payload["schema_version"]),
                rights_reference=str(payload["rights_reference"]),
                status=str(payload["status"]),
            )
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise ValueError("invalid shard manifest") from error


@dataclass(frozen=True)
class BatchManifest:
    """Committed deterministic merge output and its accounting evidence."""

    batch_id: str
    historical_cutoff: str
    input_manifests: tuple[str, ...]
    output_objects: tuple[ObjectRef, ...]
    input_records: int
    valid_records: int
    rejected_records: int
    duplicate_records: int
    schema_version: str = "1.0.0"
    status: str = "COMPLETE"

    def __post_init__(self) -> None:
        if self.status != "COMPLETE":
            raise ValueError("batch manifest status must be COMPLETE")
        _aware_datetime(self.historical_cutoff, "historical_cutoff")
        counts = (
            self.input_records,
            self.valid_records,
            self.rejected_records,
            self.duplicate_records,
        )
        if any(value < 0 for value in counts):
            raise ValueError("batch counts must be nonnegative")
        if self.valid_records + self.rejected_records + self.duplicate_records != self.input_records:
            raise ValueError("batch accounting does not reconcile to input_records")

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _aware_datetime(value: str, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{name} must be ISO 8601") from error
    if parsed.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone offset")
    return parsed
