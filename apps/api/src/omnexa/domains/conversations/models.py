"""Conversation domain models."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Project(Base):
    __tablename__ = "projects"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    name = mapped_column(String(255), nullable=False)
    description = mapped_column(Text(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    project_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    title = mapped_column(String(255), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped["Project | None"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    conversation_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    role = mapped_column(String(50), nullable=False)
    content = mapped_column(Text(), nullable=True)
    usage_prompt_tokens = mapped_column(Integer(), nullable=True)
    usage_completion_tokens = mapped_column(Integer(), nullable=True)
    usage_total_tokens = mapped_column(Integer(), nullable=True)
    model = mapped_column(String(100), nullable=True)
    provider = mapped_column(String(100), nullable=True)
    metadata_json = mapped_column(JSON(), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")
