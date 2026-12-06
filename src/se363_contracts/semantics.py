"""Small, side-effect-free reference semantics for the P0 contracts."""

from __future__ import annotations

import copy
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


class EventVersionGap(ValueError):
    """Raised when an event update skips an expected version."""


@dataclass(frozen=True)
class UpdateApplication:
    state: dict | None
    seen_update_ids: frozenset[str]
    disposition: str


def canonicalize_url(url: str) -> str:
    """Return the V1 canonical URL used by article identity."""
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme not in {"http", "https"} or not host:
        raise ValueError("article URL must be an absolute HTTP(S) URL")

    port = parsed.port
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if port is None or default_port else f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")

    query_pairs = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_QUERY_KEYS
    ]
    query = urlencode(sorted(query_pairs))
    return urlunsplit((scheme, netloc, path, query, ""))


def article_id_for(source: str, url: str) -> str:
    """Return SHA-256(lowercase source + newline + canonical URL)."""
    normalized_source = source.strip().lower()
    if not normalized_source:
        raise ValueError("source must not be empty")
    material = f"{normalized_source}\n{canonicalize_url(url)}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def normalize_text(value: str) -> str:
    """Apply the V1 NFC/newline/whitespace normalization."""
    normalized = unicodedata.normalize("NFC", value).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in normalized.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def content_hash_for(title: str, clean_content: str) -> str:
    """Hash normalized title and content with an unambiguous separator."""
    material = f"{normalize_text(title)}\n\n{normalize_text(clean_content)}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def assign_article_versions(observations: Iterable[Mapping[str, str]]) -> list[dict]:
    """Assign deterministic versions in first-observed order for a bounded set."""
    ordered = sorted(observations, key=lambda row: (row["collected_at"], row["ingestion_id"]))
    seen_ingestions: set[str] = set()
    hashes_by_article: dict[str, dict[str, int]] = {}
    assignments: list[dict] = []

    for observation in ordered:
        ingestion_id = observation["ingestion_id"]
        if ingestion_id in seen_ingestions:
            continue
        seen_ingestions.add(ingestion_id)

        canonical_url = canonicalize_url(observation["original_url"])
        article_id = article_id_for(observation["source"], canonical_url)
        content_hash = content_hash_for(observation["title"], observation["clean_content"])
        article_hashes = hashes_by_article.setdefault(article_id, {})

        if content_hash in article_hashes:
            version = article_hashes[content_hash]
            disposition = "DUPLICATE"
        else:
            version = len(article_hashes) + 1
            article_hashes[content_hash] = version
            disposition = "NEW" if version == 1 else "REVISED"

        assignments.append(
            {
                "ingestion_id": ingestion_id,
                "article_id": article_id,
                "canonical_url": canonical_url,
                "content_hash": content_hash,
                "article_version": version,
                "disposition": disposition,
            }
        )

    return assignments


def count_logical_articles(memberships: Iterable[Mapping[str, object]], event_id: str) -> int:
    """Count distinct article identities, never article revisions."""
    return len({row["article_id"] for row in memberships if row["event_id"] == event_id})


def validate_embedding(embedding: Mapping[str, object]) -> None:
    """Validate the cross-field invariant JSON Schema cannot express."""
    dimension = embedding.get("dimension")
    vector = embedding.get("vector")
    if not isinstance(dimension, int) or isinstance(dimension, bool) or dimension < 1:
        raise ValueError("embedding dimension must be a positive integer")
    if not isinstance(vector, list) or len(vector) != dimension:
        raise ValueError("embedding dimension must equal vector length")


def apply_event_update(
    current_state: Mapping[str, object] | None,
    seen_update_ids: frozenset[str],
    update: Mapping[str, object],
) -> UpdateApplication:
    """Apply one full-snapshot update with replay and version guards."""
    update_id = str(update["update_id"])
    if update_id in seen_update_ids:
        return UpdateApplication(copy.deepcopy(current_state), seen_update_ids, "REPLAY_IGNORED")

    event_id = str(update["event_id"])
    version = int(update["event_version"])
    snapshot = update["state_snapshot"]
    if not isinstance(snapshot, Mapping):
        raise ValueError("state_snapshot must be an object")
    if snapshot.get("event_id") != event_id or snapshot.get("event_version") != version:
        raise ValueError("event update envelope and state_snapshot must agree")

    if current_state is None:
        expected_version = 1
    else:
        if current_state.get("event_id") != event_id:
            raise ValueError("event update key does not match current state")
        expected_version = int(current_state["event_version"]) + 1

    if version < expected_version:
        return UpdateApplication(
            copy.deepcopy(dict(current_state)) if current_state is not None else None,
            seen_update_ids | {update_id},
            "STALE_IGNORED",
        )
    if version > expected_version:
        raise EventVersionGap(f"expected event_version {expected_version}, received {version}")

    return UpdateApplication(
        copy.deepcopy(dict(snapshot)),
        seen_update_ids | {update_id},
        "APPLIED",
    )
