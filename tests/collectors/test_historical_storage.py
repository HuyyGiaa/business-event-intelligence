"""Conditional S3 publication behavior."""

from __future__ import annotations

from se363_collectors.historical.storage import S3ObjectStore


class _Response:
    def close(self) -> None:
        pass

    def release_conn(self) -> None:
        pass


class _Client:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def _execute(self, *args: object, **kwargs: object) -> _Response:
        self.calls.append((*args, kwargs))
        return _Response()


def test_immutable_put_uses_atomic_if_none_match_request() -> None:
    store = object.__new__(S3ObjectStore)
    store.bucket = "se363-lakehouse"
    store._client = _Client()

    store.put_bytes("landing/worldbank/run/part.jsonl", b"payload", if_absent=True)

    call = store._client.calls[0]
    assert call[0:4] == (
        "PUT",
        "se363-lakehouse",
        "landing/worldbank/run/part.jsonl",
        b"payload",
    )
    assert call[4]["headers"]["If-None-Match"] == "*"
