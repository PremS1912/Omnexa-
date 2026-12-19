"""Files service (Phase 7): upload, list, download, extract, delete.

Tenant isolation: every operation takes the caller's organization id
(resolved from the access token + membership check in the route layer)
and every repository query filters on it. A file belonging to another
organization is indistinguishable from a missing file (404).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.core.uuid7 import uuid7
from omnexa.domains.files.exceptions import (
    ExtractionFailed,
    ExtractionUnsupported,
    FileNotFound,
)
from omnexa.domains.files.extraction import ExtractedText, extract_text
from omnexa.domains.files.models import StoredFile
from omnexa.domains.files.repository import FilesRepository
from omnexa.domains.files.storage import FileStorage
from omnexa.domains.files.validation import validate_upload


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class FilesService:
    def __init__(
        self,
        session: AsyncSession,
        repo: FilesRepository,
        storage: FileStorage,
        settings: Settings,
        *,
        actor_user_id: UUID | None = None,
    ) -> None:
        self.session = session
        self.repo = repo
        self.storage = storage
        self.settings = settings
        self.actor_user_id = actor_user_id

    async def upload(
        self,
        organization_id: UUID,
        *,
        filename: str | None,
        declared_content_type: str | None,
        data: bytes,
    ) -> StoredFile:
        validated = validate_upload(
            filename,
            declared_content_type,
            data,
            max_bytes=self.settings.files_max_upload_bytes,
        )
        file_id = uuid7()
        storage_key = f"{organization_id}/{file_id}/{validated.filename}"
        # Store bytes first; only then record metadata, so a metadata row
        # never points at content that was not written.
        await self.storage.put(storage_key, data, validated.content_type)

        record = StoredFile(
            id=file_id,
            organization_id=organization_id,
            created_by_user_id=self.actor_user_id,
            filename=validated.filename,
            content_type=validated.content_type,
            extension=validated.extension,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_backend=self.storage.backend_name,
            storage_key=storage_key,
            status="uploaded",
            extraction_status="pending",
            chunk_count=0,
        )
        # Probe extraction now so the document states its own status; the
        # extracted text itself is re-derived from storage when needed
        # (Phase 8 indexing) rather than duplicated in the database.
        try:
            extracted = extract_text(validated.extension, data)
        except ExtractionUnsupported as exc:
            record.extraction_status = "unsupported"
            record.failure_reason = exc.message
        except ExtractionFailed as exc:
            record.extraction_status = "failed"
            record.failure_reason = exc.message
        else:
            record.extraction_status = "extracted"
            record.extractor = extracted.extractor
            record.extracted_char_count = len(extracted.text)
        try:
            await self.repo.add(record)
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            # Best-effort cleanup so a failed insert leaves no orphan bytes.
            try:
                await self.storage.delete(storage_key)
            except Exception:
                pass
            raise
        return record

    async def get(self, organization_id: UUID, file_id: UUID) -> StoredFile:
        record = await self.repo.get(organization_id, file_id)
        if record is None:
            raise FileNotFound()
        return record

    async def list(
        self, organization_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[StoredFile]:
        return await self.repo.list(organization_id, limit=limit, offset=offset)

    async def download(self, organization_id: UUID, file_id: UUID) -> tuple[StoredFile, bytes]:
        record = await self.get(organization_id, file_id)
        data = await self.storage.get(record.storage_key)
        return record, data

    async def extracted_text(
        self, organization_id: UUID, file_id: UUID
    ) -> tuple[StoredFile, ExtractedText]:
        record, data = await self.download(organization_id, file_id)
        return record, extract_text(record.extension, data)

    async def delete(self, organization_id: UUID, file_id: UUID) -> None:
        record = await self.get(organization_id, file_id)
        # Delete bytes first: if storage fails the metadata row remains and
        # the delete can be retried. Phase 8 chunks reference this row with
        # ON DELETE CASCADE, so they are removed with it.
        await self.storage.delete(record.storage_key)
        await self.repo.delete(record)
        await self.session.commit()

    async def mark_status(
        self,
        record: StoredFile,
        *,
        status: str,
        failure_reason: str | None = None,
        chunk_count: int | None = None,
        embedding_model: str | None = None,
        indexed: bool = False,
    ) -> StoredFile:
        """Update lifecycle fields (used by Phase 8 indexing)."""
        record.status = status
        record.failure_reason = failure_reason
        if chunk_count is not None:
            record.chunk_count = chunk_count
        if embedding_model is not None:
            record.embedding_model = embedding_model
        if indexed:
            record.indexed_at = _utcnow()
        record.updated_at = _utcnow()
        await self.session.flush()
        return record
