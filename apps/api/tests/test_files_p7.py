"""P7 — Files & documents tests.

Upload validation (size/type/magic bytes), tenant isolation on every
operation, local-disk storage, S3 fail-closed behaviour and SigV4
signing (mock transport, no network), and honest extraction status for
formats without a parser library.
"""

import hashlib
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from omnexa.core.config import Settings, get_settings
from omnexa.domains.files.deps import get_file_storage
from omnexa.domains.files.exceptions import (
    StorageError,
    StorageNotConfigured,
    UnsupportedFileType,
)
from omnexa.domains.files.storage import (
    LocalDiskStorage,
    S3CompatibleStorage,
    build_storage,
)
from omnexa.domains.files.validation import sanitize_filename, validate_upload
from omnexa.main import app


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _use_tmp_storage(tmp_path: Path) -> LocalDiskStorage:
    storage = LocalDiskStorage(tmp_path / "files")
    app.dependency_overrides[get_file_storage] = lambda: storage
    return storage


async def _upload(
    client: AsyncClient,
    token: str,
    filename: str,
    data: bytes,
    content_type: str,
) -> Any:
    return await client.post(
        "/api/v1/files",
        files={"file": (filename, data, content_type)},
        headers=_auth(token),
    )


class TestUploadValidationUnit:
    def test_sanitize_strips_paths(self) -> None:
        assert sanitize_filename("../../etc/notes.txt") == "notes.txt"
        assert sanitize_filename("C:\\Users\\x\\report.md") == "report.md"

    def test_rejects_unsupported_extension(self) -> None:
        with pytest.raises(UnsupportedFileType) as excinfo:
            validate_upload("evil.exe", "application/octet-stream", b"MZ", max_bytes=100)
        assert getattr(excinfo.value, "status_code", None) == 415

    def test_rejects_magic_mismatch(self) -> None:
        with pytest.raises(UnsupportedFileType) as excinfo:
            validate_upload("fake.pdf", "application/pdf", b"not a pdf", max_bytes=100)
        assert getattr(excinfo.value, "status_code", None) == 415

    def test_rejects_binary_disguised_as_text(self) -> None:
        with pytest.raises(UnsupportedFileType) as excinfo:
            validate_upload("notes.txt", "text/plain", b"a\x00b", max_bytes=100)
        assert getattr(excinfo.value, "status_code", None) == 415

    def test_rejects_mismatched_declared_type(self) -> None:
        with pytest.raises(UnsupportedFileType) as excinfo:
            validate_upload("notes.txt", "image/png", b"hello", max_bytes=100)
        assert getattr(excinfo.value, "status_code", None) == 415


class TestFilesApi:
    @pytest.mark.asyncio
    async def test_upload_list_get_download_text_delete(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p7crud")
        content = b"# Pricing\n\nOur starter plan costs 999 rupees per month.\n"
        created = await _upload(async_client, token, "pricing.md", content, "text/markdown")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["filename"] == "pricing.md"
        assert body["status"] == "uploaded"
        assert body["extraction_status"] == "extracted"
        assert body["sha256"] == hashlib.sha256(content).hexdigest()
        assert body["size_bytes"] == len(content)
        file_id = body["id"]

        listed = await async_client.get("/api/v1/files", headers=_auth(token))
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()] == [file_id]

        fetched = await async_client.get(f"/api/v1/files/{file_id}", headers=_auth(token))
        assert fetched.status_code == 200
        assert fetched.json()["id"] == file_id

        downloaded = await async_client.get(
            f"/api/v1/files/{file_id}/download", headers=_auth(token)
        )
        assert downloaded.status_code == 200
        assert downloaded.content == content
        assert "attachment" in downloaded.headers["content-disposition"]

        text = await async_client.get(f"/api/v1/files/{file_id}/text", headers=_auth(token))
        assert text.status_code == 200
        assert "starter plan" in text.json()["text"]

        deleted = await async_client.delete(f"/api/v1/files/{file_id}", headers=_auth(token))
        assert deleted.status_code == 204
        gone = await async_client.get(f"/api/v1/files/{file_id}", headers=_auth(token))
        assert gone.status_code == 404
        # Bytes are gone from disk too.
        assert list((tmp_path / "files").rglob("pricing.md")) == []

    @pytest.mark.asyncio
    async def test_csv_and_json_extraction(self, async_client: AsyncClient, tmp_path: Path) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p7extract")
        csv_created = await _upload(
            async_client, token, "prices.csv", b"plan,price\nstarter,999\n", "text/csv"
        )
        assert csv_created.status_code == 201, csv_created.text
        csv_text = await async_client.get(
            f"/api/v1/files/{csv_created.json()['id']}/text", headers=_auth(token)
        )
        assert "starter | 999" in csv_text.json()["text"]

        json_created = await _upload(
            async_client,
            token,
            "config.json",
            b'{"company": {"name": "Acme", "city": "Chennai"}}',
            "application/json",
        )
        assert json_created.status_code == 201, json_created.text
        json_text = await async_client.get(
            f"/api/v1/files/{json_created.json()['id']}/text", headers=_auth(token)
        )
        assert "company.name: Acme" in json_text.json()["text"]

    @pytest.mark.asyncio
    async def test_pdf_without_parser_is_honest_unsupported(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p7pdf")
        created = await _upload(
            async_client, token, "doc.pdf", b"%PDF-1.4 fake body", "application/pdf"
        )
        assert created.status_code == 201, created.text
        # Stored and downloadable, but extraction status is honest: either a
        # real parser is installed (extracted/failed) or it is unsupported.
        assert created.json()["extraction_status"] in ("unsupported", "failed", "extracted")
        if created.json()["extraction_status"] == "unsupported":
            text = await async_client.get(
                f"/api/v1/files/{created.json()['id']}/text", headers=_auth(token)
            )
            assert text.status_code == 422
            assert "pypdf" in text.json()["detail"]

    @pytest.mark.asyncio
    async def test_validation_errors(self, async_client: AsyncClient, tmp_path: Path) -> None:
        _use_tmp_storage(tmp_path)
        token = await _register(async_client, "p7valid")
        bad_ext = await _upload(
            async_client, token, "evil.exe", b"MZ123", "application/octet-stream"
        )
        assert bad_ext.status_code == 415
        empty = await _upload(async_client, token, "empty.txt", b"", "text/plain")
        assert empty.status_code == 422
        fake_pdf = await _upload(async_client, token, "fake.pdf", b"hello", "application/pdf")
        assert fake_pdf.status_code == 415
        unauthenticated = await async_client.get("/api/v1/files")
        assert unauthenticated.status_code == 401

    @pytest.mark.asyncio
    async def test_oversized_upload_rejected(
        self, async_client: AsyncClient, tmp_path: Path
    ) -> None:
        _use_tmp_storage(tmp_path)
        small = Settings(  # type: ignore[call-arg]
            FILES_MAX_UPLOAD_BYTES=16,
        )
        app.dependency_overrides[get_settings] = lambda: small
        try:
            token = await _register(async_client, "p7big")
            created = await _upload(async_client, token, "big.txt", b"x" * 64, "text/plain")
            assert created.status_code == 413, created.text
        finally:
            app.dependency_overrides.pop(get_settings, None)

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, async_client: AsyncClient, tmp_path: Path) -> None:
        _use_tmp_storage(tmp_path)
        owner = await _register(async_client, "p7owner")
        intruder = await _register(async_client, "p7intruder")
        created = await _upload(
            async_client, owner, "secret.txt", b"owner only content", "text/plain"
        )
        assert created.status_code == 201, created.text
        file_id = created.json()["id"]
        owner_org = created.json()["organization_id"]

        # Another tenant cannot see, download, read text of, or delete it.
        for method, path in (
            ("GET", f"/api/v1/files/{file_id}"),
            ("GET", f"/api/v1/files/{file_id}/download"),
            ("GET", f"/api/v1/files/{file_id}/text"),
            ("DELETE", f"/api/v1/files/{file_id}"),
        ):
            response = await async_client.request(method, path, headers=_auth(intruder))
            assert response.status_code == 404, (method, path, response.text)
        listed = await async_client.get("/api/v1/files", headers=_auth(intruder))
        assert listed.json() == []

        # Forging the owner's organization header does not help: membership
        # is verified server-side.
        forged = await async_client.get(
            f"/api/v1/files/{file_id}",
            headers={**_auth(intruder), "X-Organization-ID": owner_org},
        )
        assert forged.status_code == 403

        # Owner still has the file.
        still = await async_client.get(f"/api/v1/files/{file_id}", headers=_auth(owner))
        assert still.status_code == 200


class TestStorageBackends:
    @pytest.mark.asyncio
    async def test_local_storage_roundtrip_and_traversal_guard(self, tmp_path: Path) -> None:
        storage = LocalDiskStorage(tmp_path)
        await storage.put("org/file/notes.txt", b"hello", "text/plain")
        assert await storage.get("org/file/notes.txt") == b"hello"
        await storage.delete("org/file/notes.txt")
        await storage.delete("org/file/notes.txt")  # idempotent
        with pytest.raises(StorageError):
            await storage.put("../escape.txt", b"x", "text/plain")

    def test_s3_without_credentials_fails_closed(self) -> None:
        with pytest.raises(StorageNotConfigured):
            S3CompatibleStorage(bucket="", access_key="", secret_key="")
        with pytest.raises(StorageNotConfigured):
            S3CompatibleStorage(bucket="b", access_key="k", secret_key="")

    def test_build_storage_unknown_backend_fails_closed(self) -> None:
        settings = Settings(FILES_STORAGE_BACKEND="carrier-pigeon")  # type: ignore[call-arg]
        with pytest.raises(StorageNotConfigured):
            build_storage(settings)
        s3_settings = Settings(FILES_STORAGE_BACKEND="s3")  # type: ignore[call-arg]
        with pytest.raises(StorageNotConfigured):
            build_storage(s3_settings)

    @pytest.mark.asyncio
    async def test_s3_signed_requests_via_mock_transport(self) -> None:
        seen: list[httpx.Request] = []
        store: dict[str, bytes] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            key = request.url.path
            if request.method == "PUT":
                store[key] = request.content
                return httpx.Response(200)
            if request.method == "GET":
                if key not in store:
                    return httpx.Response(404)
                return httpx.Response(200, content=store[key])
            if request.method == "DELETE":
                store.pop(key, None)
                return httpx.Response(204)
            return httpx.Response(405)

        storage = S3CompatibleStorage(
            bucket="omnexa-files",
            access_key="test-access",
            secret_key="test-secret",
            region="ap-south-1",
            endpoint="https://s3.example.test",
            transport=httpx.MockTransport(handler),
        )
        await storage.put("org/file/notes.txt", b"s3 hello", "text/plain")
        assert await storage.get("org/file/notes.txt") == b"s3 hello"
        await storage.delete("org/file/notes.txt")
        assert store == {}
        for request in seen:
            authorization = request.headers["authorization"]
            assert authorization.startswith("AWS4-HMAC-SHA256 Credential=test-access/")
            assert "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date" in (
                authorization
            )
            assert (
                request.headers["x-amz-content-sha256"]
                == hashlib.sha256(request.content).hexdigest()
            )
