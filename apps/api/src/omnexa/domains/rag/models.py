"""RAG domain models (Phase 8).

One row per chunk: the chunk text (so citations render without
re-extracting), its character anchors in the extracted document, and its
embedding as JSONB with the model that produced it. JSONB is the source
of truth; vectors are scored with application-side cosine similarity by
default, or in SQL via the optional pgvector ``embedding_vector``
column (migration 0025, deliberately unmapped here because it may not
exist — see ``vector_store`` and the ``/rag/status`` endpoint).
Deleting a file cascades to its chunks.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("file_id", "chunk_index", name="uq_document_chunks_file_index"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("stored_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer(), nullable=False)
    text: Mapped[str] = mapped_column(Text(), nullable=False)
    char_start: Mapped[int] = mapped_column(Integer(), nullable=False)
    char_end: Mapped[int] = mapped_column(Integer(), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(JSONB(), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    embedding_dimension: Mapped[int] = mapped_column(Integer(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
