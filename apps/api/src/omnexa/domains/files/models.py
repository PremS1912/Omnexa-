"""Files domain models (Phase 7).

Bytes live outside the database (see ``storage.py``); this table is the
tenant-scoped metadata record. ``status`` is the document lifecycle shared
with Phase 8 indexing: ``uploaded`` -> ``indexing`` -> ``ready`` /
``failed``. A document is only retrievable (Phase 8) when ``ready``.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class StoredFile(Base):
    __tablename__ = "stored_files"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger(), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_backend: Mapped[str] = mapped_column(String(20), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    # uploaded | indexing | ready | failed
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="uploaded", index=True
    )
    # pending | extracted | unsupported | failed
    extraction_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    extractor: Mapped[str | None] = mapped_column(String(100), nullable=True)
    extracted_char_count: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    embedding_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
