"""RAG domain schemas (Phase 8)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class IndexFileResponse(BaseModel):
    file_id: UUID
    filename: str
    status: str
    chunk_count: int
    embedding_model: str
    embedding_is_dev_fallback: bool
    # Honest mode: "semantic" (real model) or "lexical" (word-overlap
    # hash fallback, model lexical-hash-v1). Never conflated.
    embedding_mode: str = ""
    embedding_is_lexical_fallback: bool = False
    indexed_at: datetime | None = None


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_id: UUID
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    embedding_model: str
    embedding_dimension: int
    created_at: datetime


class RetrieveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=50)
    file_ids: list[UUID] | None = Field(default=None, max_length=100)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)


class Citation(BaseModel):
    """Structural citation: the exact chunk a result came from."""

    file_id: UUID
    filename: str
    chunk_id: UUID
    chunk_index: int
    char_start: int
    char_end: int


class RetrievedChunk(BaseModel):
    score: float
    text: str
    citation: Citation


class RetrieveResponse(BaseModel):
    query: str
    embedding_model: str
    embedding_is_dev_fallback: bool
    embedding_mode: str = ""
    embedding_is_lexical_fallback: bool = False
    results: list[RetrievedChunk]


class RagStatusResponse(BaseModel):
    # Actual provider in use (e.g. "lexical-hash", "gateway"), not the
    # raw RAG_EMBEDDING_PROVIDER setting ("auto").
    embedding_provider: str
    embedding_model: str
    embedding_is_dev_fallback: bool
    embedding_mode: str = ""
    embedding_is_lexical_fallback: bool = False
    vector_storage: str
    pgvector_available: bool
    chunk_size_chars: int
    chunk_overlap_chars: int
