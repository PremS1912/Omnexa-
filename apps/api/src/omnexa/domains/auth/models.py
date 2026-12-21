"""Auth domain models."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    email = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash = mapped_column(String(255), nullable=False)
    first_name = mapped_column(String(255), nullable=True)
    last_name = mapped_column(String(255), nullable=True)
    is_active = mapped_column(Boolean(), nullable=False, default=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Organization(Base):
    __tablename__ = "organizations"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    name = mapped_column(String(255), nullable=False)
    slug = mapped_column(String(255), nullable=False, unique=True, index=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "organization_id", name="uq_membership_user_org"),
    )

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = mapped_column(String(50), nullable=False, default="member")
    joined_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    user: Mapped["User"] = relationship(back_populates="memberships")
    organization: Mapped["Organization"] = relationship(back_populates="memberships")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = mapped_column(String(64), nullable=False, unique=True)
    family_id = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    is_revoked = mapped_column(Boolean(), nullable=False, default=False)
    expires_at = mapped_column(DateTime(timezone=True), nullable=False)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    revoked_at = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")
    organization: Mapped["Organization"] = relationship(back_populates="refresh_tokens")


class LoginLockout(Base):
    """DB-backed failed-login lockout (P3/P29, migration 0024).

    One row per (email, client IP) key, stored only as a SHA-256 hash
    so the table is not a list of attacked emails/IPs. Shared across
    API replicas, unlike the former in-memory tracker.
    """

    __tablename__ = "login_lockouts"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    key_hash = mapped_column(String(64), nullable=False, unique=True, index=True)
    failure_count = mapped_column(Integer(), nullable=False, default=0)
    window_started_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    locked_until = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PasswordResetToken(Base):
    """Single-use, expiring password-reset token (migration 0029).

    Only the SHA-256 hash is stored; the raw token exists solely in
    the emailed link. ``used_at`` is claimed atomically on reset so a
    token cannot be replayed, even concurrently.
    """

    __tablename__ = "password_reset_tokens"

    id = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at = mapped_column(DateTime(timezone=True), nullable=False)
    used_at = mapped_column(DateTime(timezone=True), nullable=True)
    created_at = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    user: Mapped["User"] = relationship()
