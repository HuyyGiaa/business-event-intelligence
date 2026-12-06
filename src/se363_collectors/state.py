"""Local, atomic collector progress with separate discovery and observation state."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


class StateError(RuntimeError):
    """Raised when local collector state is corrupt or internally inconsistent."""


@dataclass(frozen=True)
class ObservationReservation:
    ingestion_id: str
    status: str
    collected_at: datetime


class JsonStateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._state = self._load()

    def cursor(self, source: str, category: str) -> dict[str, str] | None:
        cursor = self._feed(source, category, create=False).get("cursor")
        return dict(cursor) if cursor else None

    def record_discovery(
        self,
        source: str,
        category: str,
        article_id: str,
        published_at: str | None,
        *,
        metadata_hash: str | None = None,
        processing_disposition: str = "DISCOVERED_METADATA_ONLY",
    ) -> None:
        feed = self._feed(source, category)
        feed["discovered"][article_id] = {
            "published_at": published_at,
            "metadata_hash": metadata_hash,
            "rights_scope": "METADATA_DISCOVERY_ONLY",
            "processing_disposition": processing_disposition,
        }
        candidate = {"published_at": published_at, "article_id": article_id}
        if published_at is not None and self._cursor_key(candidate) > self._cursor_key(
            feed.get("cursor")
        ):
            feed["cursor"] = candidate
        self._write()

    def was_discovered(self, source: str, category: str, article_id: str) -> bool:
        feed = self._feed(source, category, create=False)
        return article_id in feed.get("discovered", {})

    def discovery_hash(self, source: str, category: str, article_id: str) -> str | None:
        feed = self._feed(source, category, create=False)
        discovery = feed.get("discovered", {}).get(article_id)
        if not discovery:
            return None
        value = discovery.get("metadata_hash")
        return str(value) if value else None

    def reserve_observation(
        self,
        source: str,
        category: str,
        article_id: str,
        content_hash: str,
        collected_at: datetime,
    ) -> ObservationReservation:
        if collected_at.utcoffset() is None:
            raise ValueError("collected_at must be timezone-aware")
        normalized_collected_at = collected_at.astimezone(UTC).replace(microsecond=0)
        feed = self._feed(source, category)
        key = self._observation_key(article_id, content_hash)
        existing = feed["observations"].get(key)
        if existing is None:
            existing = {
                "ingestion_id": str(uuid4()),
                "status": "PENDING",
                "collected_at": _utc_iso(normalized_collected_at),
            }
            feed["observations"][key] = existing
            self._write()
        try:
            reserved_at = datetime.fromisoformat(str(existing["collected_at"]))
        except (KeyError, ValueError) as error:
            raise StateError(f"invalid observation reservation: {key}") from error
        return ObservationReservation(
            ingestion_id=str(existing["ingestion_id"]),
            status=str(existing["status"]),
            collected_at=reserved_at,
        )

    def commit_observation(
        self,
        source: str,
        category: str,
        article_id: str,
        content_hash: str,
    ) -> None:
        feed = self._feed(source, category)
        key = self._observation_key(article_id, content_hash)
        observation = feed["observations"].get(key)
        if observation is None:
            raise StateError(f"cannot commit unreserved observation: {key}")
        if observation["status"] != "COMMITTED":
            observation["status"] = "COMMITTED"
            self._write()

    def observation_status(
        self,
        source: str,
        category: str,
        article_id: str,
        content_hash: str,
    ) -> str | None:
        feed = self._feed(source, category, create=False)
        observation = feed.get("observations", {}).get(
            self._observation_key(article_id, content_hash)
        )
        return str(observation["status"]) if observation else None

    def publication_status(
        self,
        source: str,
        category: str,
        article_id: str,
        content_hash: str,
        topic: str,
    ) -> str | None:
        feed = self._feed(source, category, create=False)
        publication = (
            feed.get("publications", {})
            .get(topic, {})
            .get("records", {})
            .get(self._observation_key(article_id, content_hash))
        )
        return str(publication["status"]) if publication else None

    def publication_cursor(
        self, source: str, category: str, topic: str
    ) -> dict[str, str] | None:
        feed = self._feed(source, category, create=False)
        cursor = feed.get("publications", {}).get(topic, {}).get("cursor")
        return dict(cursor) if cursor else None

    def acknowledge_publication(
        self,
        source: str,
        category: str,
        article_id: str,
        content_hash: str,
        topic: str,
        published_at: str | None = None,
    ) -> None:
        feed = self._feed(source, category)
        key = self._observation_key(article_id, content_hash)
        if key not in feed["observations"]:
            raise StateError(f"cannot publish unreserved observation: {key}")
        publications = feed["publications"].setdefault(
            topic, {"cursor": None, "records": {}}
        )
        records = publications["records"]
        changed = records.get(key, {}).get("status") != "ACKNOWLEDGED"
        if changed:
            records[key] = {"status": "ACKNOWLEDGED"}
        candidate = {"published_at": published_at, "article_id": article_id}
        if published_at is not None and self._cursor_key(candidate) > self._cursor_key(
            publications.get("cursor")
        ):
            publications["cursor"] = candidate
            changed = True
        if changed:
            self._write()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "feeds": {}}
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise StateError(f"invalid JSON state at {self.path}") from error
        if (
            not isinstance(state, dict)
            or state.get("version") != 1
            or not isinstance(state.get("feeds"), dict)
        ):
            raise StateError(f"unsupported state structure at {self.path}")
        return state

    def _feed(
        self, source: str, category: str, *, create: bool = True
    ) -> dict[str, Any]:
        key = f"{source}:{category}"
        feeds = self._state["feeds"]
        if key not in feeds:
            if not create:
                return {}
            feeds[key] = {
                "cursor": None,
                "discovered": {},
                "observations": {},
                "publications": {},
            }
        feed = feeds[key]
        feed.setdefault("publications", {})
        return feed

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=self.path.parent,
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            text=True,
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(
                    self._state, handle, ensure_ascii=False, indent=2, sort_keys=True
                )
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, self.path)
        finally:
            temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _cursor_key(cursor: dict[str, str | None] | None) -> tuple[str, str]:
        if not cursor or cursor.get("published_at") is None:
            return ("", "")
        return (str(cursor["published_at"]), str(cursor["article_id"]))

    @staticmethod
    def _observation_key(article_id: str, content_hash: str) -> str:
        return f"{article_id}:{content_hash}"


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
