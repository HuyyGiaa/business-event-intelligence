"""Local file storage: one JSON work file per article, written atomically, per annotator and dataset.

Layout under the data root::

    ANNOTATION_GUIDELINES_v0.5_vi.md
    datasets/{pilot,main,demo}_articles.jsonl, datasets/dataset_manifest.json
    annotations/LOCAL_ANNOTATOR.json                  # the annotator id this copy belongs to
    annotations/<annotator>/sessions.jsonl
    annotations/<annotator>/<dataset>/work/<article_id>.json
    annotations/<annotator>/<dataset>/backups/<UTC time>.zip
    annotations/<annotator>/<dataset>/exports/<UTC time>/...

Only the chosen annotator's folder is ever read, so the tool cannot show another annotator's labels.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from human_annotation import GUIDELINE_VERSION, __version__
from human_annotation.validation import (
    ARGUMENT_FLAGS,
    ARGUMENT_TYPES,
    argument_entry,
    argument_record,
    canonical_json,
    outside_event_evidence,
    to_core,
    validate_work,
)

DATASETS = ("pilot", "main", "demo")
DATASET_LABELS = {"pilot": "Pilot", "main": "Main", "demo": "Bài mẫu giả định (luyện tập)"}
STATUSES = ("not_started", "in_progress", "completed")
ANNOTATOR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")
WORK_SCHEMA = "human-annotation-work-v1"
BACKUP_EVERY_SECONDS = 600
EVENT_UID = re.compile(r"^ev_[0-9a-f]{8,32}$")


def new_event_uid() -> str:
    return f"ev_{uuid.uuid4().hex[:12]}"


EDITABLE = (
    "entities",
    "events",
    "arguments",
    "flags",
    "needs_review",
    "note",
    "no_entities_confirmed",
    "no_events_confirmed",
    "read_to_end",
    "warnings_acknowledged",
)


class StoreError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write(path: Path, data: bytes) -> None:
    """Write to a temporary file in the same folder, fsync it, then rename over the target."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    if os.name == "posix":
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)


def write_json(path: Path, obj: Any) -> None:
    atomic_write(path, (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))


class Store:
    def __init__(self, root: Path, allow_annotator_switch: bool = False) -> None:
        self.root = root.resolve()
        self.allow_switch = allow_annotator_switch
        self.lock = threading.RLock()
        self.session_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"
        self.articles: dict[str, dict[str, dict[str, Any]]] = {}
        self.order: dict[str, list[str]] = {}
        self._last_backup: dict[tuple[str, str], float] = {}
        manifest_path = self.root / "datasets" / "dataset_manifest.json"
        self.manifest = (
            json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        )
        for name in DATASETS:
            path = self.root / "datasets" / f"{name}_articles.jsonl"
            if not path.exists():
                continue
            rows = [
                json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
            ]
            self.articles[name] = {r["article_id"]: r for r in rows}
            self.order[name] = [r["article_id"] for r in rows]
        guideline = self.root / "ANNOTATION_GUIDELINES_v0.5_vi.md"
        self.guideline_path = guideline
        self.guideline_sha256 = sha256_file(guideline) if guideline.exists() else None

    # ---- annotator ----
    @property
    def lock_path(self) -> Path:
        return self.root / "annotations" / "LOCAL_ANNOTATOR.json"

    def locked_annotator(self) -> str | None:
        if self.lock_path.exists():
            return json.loads(self.lock_path.read_text(encoding="utf-8"))["annotator_id"]
        return None

    def set_annotator(self, annotator: str) -> str:
        if not ANNOTATOR_RE.match(annotator or ""):
            raise StoreError(
                "Mã annotator chỉ gồm chữ thường, số, '_' hoặc '-', dài 2–32 ký tự (ví dụ annotator_a)."
            )
        with self.lock:
            current = self.locked_annotator()
            if current and current != annotator and not self.allow_switch:
                raise StoreError(
                    f"Bản cài đặt này đã thuộc về annotator '{current}'. Mỗi người dùng một bản riêng; "
                    "không đổi mã để tránh xem hoặc ghi đè nhãn của người khác.",
                    409,
                )
            if not current:
                write_json(
                    self.lock_path,
                    {"annotator_id": annotator, "created_at": now(), "workspace_id": uuid.uuid4().hex},
                )
            self._append(
                self.root / "annotations" / annotator / "sessions.jsonl",
                {
                    "session_id": self.session_id,
                    "started_at": now(),
                    "tool_version": __version__,
                    "guideline_sha256": self.guideline_sha256,
                    "dataset_version": self.manifest.get("dataset_version"),
                },
            )
        return annotator

    def _check_annotator(self, annotator: str) -> None:
        current = self.locked_annotator()
        if not current:
            raise StoreError("Chưa chọn annotator.", 409)
        if annotator != current and not self.allow_switch:
            raise StoreError(f"Bản cài đặt này thuộc về '{current}'.", 409)

    @staticmethod
    def _append(path: Path, row: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    # ---- work records ----
    def _dataset(self, dataset: str) -> dict[str, dict[str, Any]]:
        if dataset not in self.articles:
            raise StoreError(f"Không có dataset '{dataset}'.", 404)
        return self.articles[dataset]

    def article(self, dataset: str, article_id: str) -> dict[str, Any]:
        rows = self._dataset(dataset)
        if article_id not in rows:
            raise StoreError("Không tìm thấy bài.", 404)
        return rows[article_id]

    def work_dir(self, annotator: str, dataset: str) -> Path:
        return self.root / "annotations" / annotator / dataset

    def work_path(self, annotator: str, dataset: str, article_id: str) -> Path:
        return self.work_dir(annotator, dataset) / "work" / f"{article_id}.json"

    def blank(self, annotator: str, dataset: str, article: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema": WORK_SCHEMA,
            "article_id": article["article_id"],
            "article_version": article.get("article_version"),
            "content_hash": article.get("content_hash"),
            "dataset": dataset,
            "annotator_id": annotator,
            "status": "not_started",
            "revision": 0,
            "entities": [],
            "events": [],
            "arguments": {},
            "flags": [],
            "needs_review": False,
            "note": "",
            "no_entities_confirmed": False,
            "no_events_confirmed": False,
            "read_to_end": False,
            "warnings_acknowledged": None,
            "created_at": None,
            "updated_at": None,
            "completed_at": None,
            "session_ids": [],
        }

    def load(self, annotator: str, dataset: str, article_id: str) -> dict[str, Any]:
        self._check_annotator(annotator)
        article = self.article(dataset, article_id)
        path = self.work_path(annotator, dataset, article_id)
        if path.exists():
            work = json.loads(path.read_text(encoding="utf-8"))
            self._normalise(work)
            return work
        return self.blank(annotator, dataset, article)

    def save(self, annotator: str, dataset: str, article_id: str, incoming: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            work = self.load(annotator, dataset, article_id)
            if incoming.get("revision") != work["revision"]:
                raise StoreError(
                    "Bản lưu trên đĩa mới hơn (có thể đang mở ở tab khác). Hãy tải lại bài.", 409
                )
            for key in EDITABLE:
                if key in incoming:
                    work[key] = incoming[key]
            self._normalise(work)
            stamp = now()
            work["revision"] += 1
            work["updated_at"] = stamp
            work["created_at"] = work["created_at"] or stamp
            if work["status"] == "not_started":
                work["status"] = "in_progress"
            if work["status"] == "completed":
                result = validate_work(work, self.article(dataset, article_id))
                if result["completion_blockers"]:
                    work["status"] = "in_progress"
                    work["completed_at"] = None
            if self.session_id not in work["session_ids"]:
                work["session_ids"].append(self.session_id)
            write_json(self.work_path(annotator, dataset, article_id), work)
            self._maybe_backup(annotator, dataset)
            return work

    @staticmethod
    def _normalise(work: dict[str, Any]) -> None:
        for entity in work["entities"]:
            entity.setdefault("uid", uuid.uuid4().hex)
        arguments = dict(work.get("arguments") or {})
        for event in work["events"]:
            old = event.get("uid")
            if not isinstance(old, str) or not EVENT_UID.match(old):
                # legacy ids map deterministically so repeated loads agree; missing ids get a fresh one
                legacy = f"ev_{hashlib.sha256(str(old).encode()).hexdigest()[:12]}"
                event["uid"] = legacy if old else new_event_uid()
                if old in arguments:
                    arguments[event["uid"]] = arguments.pop(old)
            event.setdefault("participants", [])
            event.setdefault("evidence", [])
        types = {ev["uid"]: ev.get("event_type") for ev in work["events"]}
        work["arguments"] = {
            k: v
            for k, v in arguments.items()
            if k in types and types[k] in ARGUMENT_TYPES and v.get("event_type") == types[k]
        }
        for entry in work["arguments"].values():
            entry["flags"] = sorted(set(entry.get("flags") or []) & set(ARGUMENT_FLAGS))
        work["flags"] = sorted(set(work.get("flags") or []))

    def set_status(
        self, annotator: str, dataset: str, article_id: str, status: str
    ) -> tuple[dict[str, Any], dict]:
        with self.lock:
            work = self.load(annotator, dataset, article_id)
            result = validate_work(work, self.article(dataset, article_id))
            if status == "completed":
                if result["completion_blockers"]:
                    raise StoreError(
                        "Chưa thể đánh dấu hoàn thành: " + "; ".join(result["completion_blockers"])
                    )
                work["status"], work["completed_at"] = "completed", now()
            elif status == "in_progress":
                work["status"], work["completed_at"] = "in_progress", None
            else:
                raise StoreError("Trạng thái không hợp lệ.")
            work["revision"] += 1
            work["updated_at"] = now()
            work["created_at"] = work["created_at"] or work["updated_at"]
            if self.session_id not in work["session_ids"]:
                work["session_ids"].append(self.session_id)
            write_json(self.work_path(annotator, dataset, article_id), work)
            return work, result

    def listing(self, annotator: str, dataset: str) -> list[dict[str, Any]]:
        self._check_annotator(annotator)
        out = []
        for aid in self.order[dataset] if dataset in self.order else self._dataset(dataset):
            art = self.articles[dataset][aid]
            path = self.work_path(annotator, dataset, aid)
            work = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            out.append(
                {
                    "article_id": aid,
                    "source": art.get("source"),
                    "title": art.get("title"),
                    "status": work["status"] if work else "not_started",
                    "needs_review": bool(work and work.get("needs_review")),
                    "updated_at": work.get("updated_at") if work else None,
                }
            )
        return out

    # ---- backup and export ----
    def _maybe_backup(self, annotator: str, dataset: str) -> None:
        key = (annotator, dataset)
        stamp = datetime.now(UTC).timestamp()
        if stamp - self._last_backup.get(key, 0) >= BACKUP_EVERY_SECONDS:
            self.backup(annotator, dataset)
            self._last_backup[key] = stamp

    def backup(self, annotator: str, dataset: str) -> Path:
        base = self.work_dir(annotator, dataset)
        target = base / "backups" / f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted((base / "work").glob("*.json")):
                archive.write(path, f"work/{path.name}")
        os.replace(tmp, target)
        return target

    def export(self, annotator: str, dataset: str) -> dict[str, Any]:
        self._check_annotator(annotator)
        with self.lock:
            rows = self._dataset(dataset)
            stamp = datetime.now(UTC)
            out = self.work_dir(annotator, dataset) / "exports" / f"{stamp:%Y%m%dT%H%M%SZ}"
            out.mkdir(parents=True, exist_ok=False)
            cores, manifest, arguments, notes, report = [], [], [], [], {}
            statuses: Counter[str] = Counter()
            review = 0
            for aid in self.order[dataset]:
                path = self.work_path(annotator, dataset, aid)
                if not path.exists():
                    statuses["not_started"] += 1
                    continue
                work = json.loads(path.read_text(encoding="utf-8"))
                statuses[work["status"]] += 1
                review += bool(work.get("needs_review"))
                core = to_core(work)
                result = validate_work(work, rows[aid])
                report[aid] = {
                    "status": work["status"],
                    "errors": result["errors"],
                    "warnings": result["warnings"],
                    "completion_blockers": result["completion_blockers"],
                }
                if work["status"] == "not_started":
                    continue
                cores.append(core)
                art = rows[aid]
                manifest.append(
                    {
                        "article_id": aid,
                        "article_version": art.get("article_version"),
                        "content_hash": art.get("content_hash"),
                        "dataset": dataset,
                        "dataset_version": self.manifest.get("dataset_version"),
                        "annotator_id": annotator,
                        "label_source": "human_independent",
                        "guideline_version": GUIDELINE_VERSION,
                        "guideline_sha256": self.guideline_sha256,
                        "tool_version": __version__,
                        "status": work["status"],
                        "needs_review": work.get("needs_review", False),
                        "flags": work.get("flags", []),
                        "created_at": work.get("created_at"),
                        "updated_at": work.get("updated_at"),
                        "completed_at": work.get("completed_at"),
                        "session_ids": work.get("session_ids", []),
                        "core_sha256": result["core_sha256"],
                        "event_uids": [ev["uid"] for ev in work["events"]],
                        "evidence_spans": [
                            [{k: s[k] for k in ("field", "start", "end", "text")} for s in ev["evidence"]]
                            for ev in work["events"]
                        ],
                        "argument_outside_event_evidence": {
                            ev["uid"]: outside_event_evidence(argument_entry(work, ev)["values"], ev)
                            for ev in work["events"]
                            if ev.get("event_type") in ARGUMENT_TYPES
                        },
                        "arguments_unreviewed": result["arguments_unreviewed"],
                        "read_to_end": work.get("read_to_end", False),
                        "no_entities_confirmed": work.get("no_entities_confirmed", False),
                        "no_events_confirmed": work.get("no_events_confirmed", False),
                        "warnings_acknowledged": bool(work.get("warnings_acknowledged")),
                    }
                )
                for index, event in enumerate(work["events"]):
                    record = argument_record(work, index, event, core["events"][index])
                    if record is not None:
                        arguments.append(record)
                if work.get("needs_review") or work.get("note") or work.get("flags"):
                    notes.append(
                        {
                            "article_id": aid,
                            "needs_review": work.get("needs_review", False),
                            "flags": work.get("flags", []),
                            "note": work.get("note", ""),
                            "argument_flags": {
                                ev_uid: entry.get("flags", [])
                                for ev_uid, entry in (work.get("arguments") or {}).items()
                                if entry.get("flags")
                            },
                        }
                    )
            progress = {
                "dataset": dataset,
                "annotator_id": annotator,
                "exported_at": now(),
                "articles": len(self.order[dataset]),
                "by_status": {s: statuses.get(s, 0) for s in STATUSES},
                "needs_review": review,
                "dataset_version": self.manifest.get("dataset_version"),
                "guideline_sha256": self.guideline_sha256,
                "tool_version": __version__,
            }
            files = {
                "annotations.jsonl": cores,
                "annotation_manifest.jsonl": manifest,
                "argument_annotations.jsonl": arguments,
                "review_notes.jsonl": notes,
            }
            for name, items in files.items():
                atomic_write(out / name, "".join(canonical_json(x) + "\n" for x in items).encode("utf-8"))
            write_json(out / "annotation_progress.json", progress)
            write_json(
                out / "validation_report.json",
                {
                    "articles_with_errors": sum(1 for r in report.values() if r["errors"]),
                    "completed_with_errors": sum(
                        1 for r in report.values() if r["errors"] and r["status"] == "completed"
                    ),
                    "articles": report,
                },
            )
            names = sorted(p.name for p in out.iterdir() if p.is_file())
            atomic_write(
                out / "SHA256SUMS", "".join(f"{sha256_file(out / n)}  {n}\n" for n in names).encode()
            )
            self.backup(annotator, dataset)
            return {"path": str(out), "progress": progress, "files": names + ["SHA256SUMS"]}
