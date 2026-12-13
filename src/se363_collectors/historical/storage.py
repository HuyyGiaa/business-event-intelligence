"""Small immutable object-store boundary with a SeaweedFS S3 implementation."""

from __future__ import annotations

import io
import os
from typing import Protocol
from urllib.parse import urlparse


class ObjectStore(Protocol):
    """Bytes-only operations required by landing, merge and checkpoint code."""

    def get_bytes(self, key: str) -> bytes: ...

    def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None: ...

    def exists(self, key: str) -> bool: ...

    def list_prefix(self, prefix: str) -> tuple[str, ...]: ...


class S3ObjectStore:
    """Path-style S3 client configured externally through standard AWS credentials."""

    def __init__(self, *, endpoint_url: str, bucket: str, region: str = "us-east-1") -> None:
        endpoint = urlparse(endpoint_url)
        if endpoint.scheme != "http" or not endpoint.netloc:
            raise ValueError("SeaweedFS endpoint_url must use internal HTTP")
        if not bucket:
            raise ValueError("bucket must not be empty")
        from minio import Minio

        self.bucket = bucket
        self._client = Minio(
            endpoint.netloc,
            access_key=os.environ["AWS_ACCESS_KEY_ID"],
            secret_key=os.environ["AWS_SECRET_ACCESS_KEY"],
            secure=False,
            region=region,
        )

    def get_bytes(self, key: str) -> bytes:
        response = self._client.get_object(self.bucket, key)
        try:
            return bytes(response.read())
        finally:
            response.close()
            response.release_conn()

    def put_bytes(self, key: str, value: bytes, *, if_absent: bool = True) -> None:
        if not if_absent:
            self._client.put_object(self.bucket, key, io.BytesIO(value), len(value))
            return
        from minio.error import S3Error

        try:
            response = self._client._execute(
                "PUT",
                self.bucket,
                key,
                value,
                headers={
                    "Content-Length": str(len(value)),
                    "Content-Type": "application/octet-stream",
                    "If-None-Match": "*",
                },
            )
            response.close()
            response.release_conn()
        except S3Error as error:
            if error.code not in {"PreconditionFailed", "ConditionalRequestConflict"}:
                raise
            if self.get_bytes(key) != value:
                raise FileExistsError(f"immutable S3 object already differs: {key}") from error

    def exists(self, key: str) -> bool:
        from minio.error import S3Error

        try:
            self._client.stat_object(self.bucket, key)
        except S3Error as error:
            if error.code in {"NoSuchKey", "NoSuchObject", "NotFound"}:
                return False
            raise
        return True

    def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(
            sorted(
                item.object_name
                for item in self._client.list_objects(
                    self.bucket, prefix=prefix, recursive=True
                )
            )
        )
