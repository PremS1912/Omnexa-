"""Provider and model domain models."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Provider(Base):
    __tablename__ = "providers"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    name = mapped_column(String(100), nullable=False, unique=True)
    display_name = mapped_column(String(255), nullable=False)
    description = mapped_column(Text(), nullable=True)
    is_active = mapped_column(Boolean(), nullable=False, default=True)
    metadata_json = mapped_column(JSON(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    models: Mapped[list["Model"]] = relationship(
        back_populates="provider", cascade="all, delete-orphan"
    )


class Model(Base):
    __tablename__ = "models"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    provider_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    canonical_id = mapped_column(String(255), nullable=False, unique=True)
    display_name = mapped_column(String(255), nullable=False)
    description = mapped_column(Text(), nullable=True)
    is_active = mapped_column(Boolean(), nullable=False, default=True)
    context_window = mapped_column(Integer(), nullable=True)
    max_output_tokens = mapped_column(Integer(), nullable=True)
    supports_chat = mapped_column(Boolean(), nullable=False, default=True)
    supports_streaming = mapped_column(Boolean(), nullable=False, default=False)
    supports_tools = mapped_column(Boolean(), nullable=False, default=False)
    supports_vision = mapped_column(Boolean(), nullable=False, default=False)
    supports_reasoning = mapped_column(Boolean(), nullable=False, default=False)
    capabilities_json = mapped_column(JSON(), nullable=True)
    input_modalities = mapped_column(JSON(), nullable=True)
    output_modalities = mapped_column(JSON(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    provider: Mapped["Provider"] = relationship(back_populates="models")
