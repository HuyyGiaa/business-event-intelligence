"""Replay-safe JSON Lines sink for Bronze-compatible observations."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class OutputError(RuntimeError):
    """Raised when an output file cannot be trusted or written."""


class OutputConflict(OutputError):
    """Raised when one ingestion ID is reused for a different payload."""


class JsonlSink:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._records = self._load_existing()

    def write(self, record: Mapping[str, Any]) -> bool:
        ingestion_id = str(record["ingestion_id"])
        materialized = dict(record)
        existing = self._records.get(ingestion_id)
        if existing is not None:
            if existing != materialized:
                raise OutputConflict(
                    f"ingestion_id {ingestion_id} has conflicting payloads"
                )
            return False

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(materialized, ensure_ascii=False, sort_keys=True))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._records[ingestion_id] = materialized
        return True

    def _load_existing(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        records: dict[str, dict[str, Any]] = {}
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
            for line_number, line in enumerate(lines, start=1):
                record = json.loads(line)
                ingestion_id = str(record["ingestion_id"])
                existing = records.get(ingestion_id)
                if existing is not None and existing != record:
                    raise OutputConflict(
                        f"ingestion_id {ingestion_id} conflicts at line {line_number}"
                    )
                records[ingestion_id] = record
        except (KeyError, OSError, TypeError, json.JSONDecodeError) as error:
            raise OutputError(f"invalid JSONL output at {self.path}") from error
        return records
