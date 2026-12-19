"""File storage abstraction (Phase 7).

Two real backends behind one interface:

- ``LocalDiskStorage`` — files under a configurable directory, written
  atomically (temp file + rename), with path-traversal guards.
- ``S3CompatibleStorage`` — the S3 HTTP API with AWS Signature Version 4
  signing, implemented over httpx (no boto3 dependency). It **fails
  closed**: constructing it without bucket/credentials raises
  ``StorageNotConfigured`` (503) instead of silently writing to local disk.

Storage keys are server-generated (``<organization_id>/<file_id>/<name>``);
client input never becomes a path.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlparse

import httpx

from omnexa.core.config import Settings
from omnexa.domains.files.exceptions import StorageError, StorageNotConfigured

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]*$")


def validate_storage_key(key: str) -> str:
    """Reject keys that could escape a storage root or confuse S3 signing."""
    if not key or len(key) > 1024 or ".." in key.split("/") or not _KEY_RE.match(key):
        raise StorageError(message=f"Invalid storage key: {key!r}")
    return key


class FileStorage(Protocol):
    """Async byte-storage interface used by the files service."""

    backend_name: str

    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


class LocalDiskStorage:
    """Store objects as files under ``root`` (created on first write)."""

    backend_name = "local"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _path_for(self, key: str) -> Path:
        validate_storage_key(key)
        root = self.root.resolve()
        path = (root / key).resolve()
        if root != path and root not in path.parents:
            raise StorageError(message="Storage key escapes the storage root.")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path_for(key)
        await asyncio.to_thread(self._put_sync, path, data)

    @staticmethod
    def _put_sync(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    async def get(self, key: str) -> bytes:
        path = self._path_for(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as exc:
            raise StorageError(message="Stored file content is missing.") from exc
        except OSError as exc:
            raise StorageError(message=f"Could not read stored file: {exc}") from exc

    async def delete(self, key: str) -> None:
        path = self._path_for(key)
        # Missing content is already the desired end state.
        await asyncio.to_thread(lambda: path.unlink(missing_ok=True))


def _signing_key(secret: str, date_stamp: str, region: str, service: str) -> bytes:
    def _hmac(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()

    key = _hmac(("AWS4" + secret).encode("utf-8"), date_stamp)
    key = _hmac(key, region)
    key = _hmac(key, service)
    return _hmac(key, "aws4_request")


class S3CompatibleStorage:
    """S3-compatible object storage via signed HTTP requests (SigV4).

    Works against AWS S3 and S3-compatible endpoints (MinIO, R2, ...).
    Path-style addressing is used when an explicit endpoint is configured;
    without one, virtual-hosted AWS addressing is used. Any missing
    configuration fails closed at construction time.
    """

    backend_name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        access_key: str,
        secret_key: str,
        region: str = "us-east-1",
        endpoint: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        missing = [
            name
            for name, value in (
                ("FILES_S3_BUCKET", bucket),
                ("FILES_S3_ACCESS_KEY", access_key),
                ("FILES_S3_SECRET_KEY", secret_key),
            )
            if not value.strip()
        ]
        if missing:
            raise StorageNotConfigured(
                message=(
                    "S3 file storage is selected but not configured; missing "
                    + ", ".join(missing)
                    + ". Refusing to fall back to local disk."
                )
            )
        self.bucket = bucket.strip()
        self.access_key = access_key.strip()
        self.secret_key = secret_key.strip()
        self.region = region.strip() or "us-east-1"
        self.endpoint = endpoint.strip().rstrip("/")
        if self.endpoint:
            parsed = urlparse(self.endpoint)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise StorageNotConfigured(
                    message="FILES_S3_ENDPOINT must be an http(s) URL with a host."
                )
        self._transport = transport
        self._timeout = timeout_seconds

    def _url_and_host(self, key: str) -> tuple[str, str]:
        quoted_key = quote(key, safe="/~")
        if self.endpoint:
            parsed = urlparse(self.endpoint)
            return f"{self.endpoint}/{self.bucket}/{quoted_key}", parsed.netloc
        host = f"{self.bucket}.s3.{self.region}.amazonaws.com"
        return f"https://{host}/{quoted_key}", host

    def _signed_headers(
        self, method: str, key: str, data: bytes, content_type: str
    ) -> dict[str, str]:
        url, host = self._url_and_host(key)
        parsed = urlparse(url)
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(data).hexdigest()
        canonical_headers = (
            f"content-type:{content_type}\n"
            f"host:{host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [
                method,
                parsed.path,
                "",
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            _signing_key(self.secret_key, date_stamp, self.region, "s3"),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return {
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={self.access_key}/{scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
            "Content-Type": content_type,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }

    async def _request(
        self,
        method: str,
        key: str,
        data: bytes = b"",
        content_type: str = "application/octet-stream",
    ) -> httpx.Response:
        validate_storage_key(key)
        url, _host = self._url_and_host(key)
        headers = self._signed_headers(method, key, data, content_type)
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=self._timeout
            ) as client:
                return await client.request(method, url, content=data, headers=headers)
        except httpx.HTTPError as exc:
            raise StorageError(message=f"S3 storage request failed: {exc}") from exc

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        response = await self._request("PUT", key, data, content_type)
        if response.status_code not in (200, 201, 204):
            raise StorageError(message=f"S3 PUT failed with HTTP {response.status_code}.")

    async def get(self, key: str) -> bytes:
        response = await self._request("GET", key)
        if response.status_code == 404:
            raise StorageError(message="Stored file content is missing.")
        if response.status_code != 200:
            raise StorageError(message=f"S3 GET failed with HTTP {response.status_code}.")
        return response.content

    async def delete(self, key: str) -> None:
        response = await self._request("DELETE", key)
        if response.status_code not in (200, 202, 204, 404):
            raise StorageError(message=f"S3 DELETE failed with HTTP {response.status_code}.")


def build_storage(settings: Settings) -> FileStorage:
    """Select the configured storage backend; unknown values fail closed."""
    backend = settings.files_storage_backend.strip().lower()
    if backend == "local":
        return LocalDiskStorage(settings.files_local_dir)
    if backend == "s3":
        return S3CompatibleStorage(
            bucket=settings.files_s3_bucket,
            access_key=settings.files_s3_access_key,
            secret_key=settings.files_s3_secret_key,
            region=settings.files_s3_region,
            endpoint=settings.files_s3_endpoint,
        )
    raise StorageNotConfigured(
        message=(
            f"Unknown FILES_STORAGE_BACKEND {settings.files_storage_backend!r}; "
            "expected 'local' or 's3'."
        )
    )
