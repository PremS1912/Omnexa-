"""Files domain schemas (Phase 7)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class StoredFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    filename: str
    content_type: str
    extension: str
    size_bytes: int
    sha256: str
    storage_backend: str
    status: str
    extraction_status: str
    extractor: str | None = None
    extracted_char_count: int | None = None
    chunk_count: int
    embedding_model: str | None = None
    failure_reason: str | None = None
    indexed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExtractedTextResponse(BaseModel):
    file_id: UUID
    filename: str
    extractor: str
    char_count: int
    text: str
