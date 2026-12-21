"""Auth service."""

import asyncio
import hashlib
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.core.config import settings
from omnexa.domains.auth.exceptions import (
    OrganizationSlugTaken,
    TokenExpired,
    TokenInvalid,
    UserAlreadyExists,
)
from omnexa.domains.auth.models import (
    LoginLockout,
    Organization,
    OrganizationMembership,
    PasswordResetToken,
    RefreshToken,
    User,
)
from omnexa.observability.audit import audit_event

_hasher = PasswordHasher()
_serializer = URLSafeTimedSerializer(
    settings.auth_access_token_secret,
    salt="auth-access-token",
)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


_dummy_hash: str | None = None


def _get_dummy_hash() -> str:
    """Argon2 hash verified for unknown users (timing-oracle defence:
    unknown-email logins must cost the same as wrong-password ones)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _hasher.hash("omnexa-dummy-password-for-timing")
    return _dummy_hash


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        result: dict[str, Any] = _serializer.loads(
            token, max_age=settings.auth_access_token_expiry_minutes * 60
        )
        return result
    except SignatureExpired:
        raise TokenExpired() from None
    except BadSignature:
        raise TokenInvalid() from None


def create_access_token(user_id: UUID, org_id: UUID, family_id: UUID) -> str:
    now = datetime.now(UTC)
    expiry = now + timedelta(minutes=settings.auth_access_token_expiry_minutes)
    payload = {
        "sub": str(user_id),
        "org": str(org_id),
        "fam": str(family_id),
        "iat": int(now.timestamp()),
        "exp": int(expiry.timestamp()),
    }
    return _serializer.dumps(payload)


class LoginAttemptTracker:
    """Failed-login lockout driven by AUTH_RATE_LIMIT_* settings.

    Retained as the in-memory reference implementation/unit-test
    surface; ``AuthService.authenticate`` uses the DB-backed
    ``login_lockouts`` table (migration 0024) so the limit is shared
    across API replicas and survives restarts.

    A key is (normalized email, client IP): locking is scoped to the
    attacking IP so an attacker cannot lock the victim out from
    everywhere. After ``auth_rate_limit_login_max`` failures inside
    ``auth_rate_limit_login_window_seconds`` the key is locked for
    ``auth_rate_limit_lockout_seconds``; even the correct password is
    refused (as generic invalid credentials) until it expires. A
    successful login clears the key. ``max <= 0`` disables lockout.
    """

    _MAX_KEYS = 10000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[tuple[str, str], list[float]] = {}
        self._locked_until: dict[tuple[str, str], float] = {}

    @staticmethod
    def _key(email: str, client_ip: str | None) -> tuple[str, str]:
        return (email.strip().lower(), client_ip or "")

    def is_locked(self, email: str, client_ip: str | None = None) -> bool:
        if settings.auth_rate_limit_login_max <= 0:
            return False
        key = self._key(email, client_ip)
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return False
            if until <= now:
                self._locked_until.pop(key, None)
                self._failures.pop(key, None)
                return False
            return True

    def record_failure(self, email: str, client_ip: str | None = None) -> bool:
        """Record a failure; return True when this failure locks the key."""
        max_failures = settings.auth_rate_limit_login_max
        if max_failures <= 0:
            return False
        window = max(settings.auth_rate_limit_login_window_seconds, 1)
        key = self._key(email, client_ip)
        now = time.monotonic()
        with self._lock:
            if len(self._failures) >= self._MAX_KEYS and key not in self._failures:
                # Bound memory: drop the oldest tracked key.
                oldest = next(iter(self._failures))
                self._failures.pop(oldest, None)
                self._locked_until.pop(oldest, None)
            attempts = [ts for ts in self._failures.get(key, []) if now - ts < window]
            attempts.append(now)
            self._failures[key] = attempts
            if len(attempts) >= max_failures:
                self._locked_until[key] = now + max(settings.auth_rate_limit_lockout_seconds, 1)
                return True
            return False

    def record_success(self, email: str, client_ip: str | None = None) -> None:
        key = self._key(email, client_ip)
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        """Clear all state (tests)."""
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


login_attempt_tracker = LoginAttemptTracker()


class AuthService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email.strip().lower()))
        return result.scalar_one_or_none()

    async def create_user(
        self,
        email: str,
        password: str,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> User:
        normalized = email.strip().lower()
        existing = await self.get_user_by_email(normalized)
        if existing is not None:
            raise UserAlreadyExists()

        user = User(
            email=normalized,
            password_hash=await asyncio.to_thread(hash_password, password),
            first_name=first_name,
            last_name=last_name,
        )
        self.session.add(user)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            await self.session.rollback()
            raise UserAlreadyExists() from exc
        return user

    # -- DB-backed login lockout (migration 0024) ---------------------
    @staticmethod
    def _lockout_key_hash(email: str, client_ip: str | None) -> str:
        return hashlib.sha256(f"{email.strip().lower()}|{client_ip or ''}".encode()).hexdigest()

    async def _get_lockout(
        self, email: str, client_ip: str | None, *, for_update: bool = False
    ) -> LoginLockout | None:
        query = select(LoginLockout).where(
            LoginLockout.key_hash == self._lockout_key_hash(email, client_ip)
        )
        if for_update:
            query = query.with_for_update()
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    @staticmethod
    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    async def _is_locked(self, email: str, client_ip: str | None) -> bool:
        if settings.auth_rate_limit_login_max <= 0:
            return False
        row = await self._get_lockout(email, client_ip)
        if row is None or row.locked_until is None:
            return False
        return self._aware(row.locked_until) > datetime.now(UTC)

    async def _record_login_failure(self, email: str, client_ip: str | None) -> bool:
        """Record a failure in the DB; True when this failure locks.

        Commits explicitly: the login route raises on failure and the
        session dependency would otherwise roll the lockout back.
        """
        max_failures = settings.auth_rate_limit_login_max
        if max_failures <= 0:
            return False
        now = datetime.now(UTC)
        window = timedelta(seconds=max(settings.auth_rate_limit_login_window_seconds, 1))
        # Row lock serializes concurrent failures for the same key so
        # increments cannot be lost (lockout race).
        row = await self._get_lockout(email, client_ip, for_update=True)
        if row is None:
            row = LoginLockout(
                key_hash=self._lockout_key_hash(email, client_ip),
                failure_count=0,
                window_started_at=now,
                updated_at=now,
            )
            self.session.add(row)
            try:
                await self.session.flush()
            except IntegrityError:
                # Concurrent first failure inserted the row; take it locked.
                await self.session.rollback()
                row = await self._get_lockout(email, client_ip, for_update=True)
                assert row is not None
        if now - self._aware(row.window_started_at) >= window:
            row.failure_count = 0
            row.window_started_at = now
            row.locked_until = None
        row.failure_count += 1
        row.updated_at = now
        locked = bool(row.failure_count >= max_failures)
        if locked:
            row.locked_until = now + timedelta(
                seconds=max(settings.auth_rate_limit_lockout_seconds, 1)
            )
        await self.session.commit()
        return locked

    async def _clear_login_failures(self, email: str, client_ip: str | None) -> None:
        row = await self._get_lockout(email, client_ip)
        if row is not None:
            await self.session.delete(row)
            await self.session.flush()

    async def authenticate(
        self, email: str, password: str, client_ip: str | None = None
    ) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        if await self._is_locked(normalized, client_ip):
            audit_event(
                "auth.login",
                outcome="locked",
                metadata={"client_ip": client_ip},
            )
            return None
        user = await self.get_user_by_email(normalized)
        if user is None or not user.is_active:
            # Same Argon2 cost as a wrong-password attempt.
            await asyncio.to_thread(verify_password, password, _get_dummy_hash())
            locked = await self._record_login_failure(normalized, client_ip)
            audit_event(
                "auth.login",
                outcome="failure",
                metadata={"client_ip": client_ip, "locked": locked, "reason": "unknown_user"},
            )
            return None
        if not await asyncio.to_thread(verify_password, password, user.password_hash):
            locked = await self._record_login_failure(normalized, client_ip)
            audit_event(
                "auth.login",
                outcome="failure",
                actor_id=user.id,
                metadata={"client_ip": client_ip, "locked": locked, "reason": "bad_password"},
            )
            return None

        org = await self._get_personal_organization(user.id)
        if org is None:
            return None

        await self._clear_login_failures(normalized, client_ip)
        audit_event(
            "auth.login",
            outcome="success",
            actor_id=user.id,
            organization_id=org.id,
            metadata={"client_ip": client_ip},
        )
        return await self.create_token_pair(user, org)

    async def _get_personal_organization(self, user_id: UUID) -> Organization | None:
        # The personal organization is the earliest owned one (created
        # at registration). A user may own further organizations, so
        # select deterministically instead of scalar_one_or_none(),
        # which raised MultipleResultsFound (login 500) for multi-org
        # owners. id (UUIDv7, time-ordered) breaks created_at ties.
        result = await self.session.execute(
            select(Organization)
            .join(OrganizationMembership)
            .where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.role == "owner",
            )
            .order_by(Organization.created_at, Organization.id)
            .limit(1)
        )
        org = result.scalars().first()
        if org is not None:
            return org
        # Member-only users (invited, own nothing) log into their
        # earliest membership organization instead of failing.
        result = await self.session.execute(
            select(Organization)
            .join(OrganizationMembership)
            .where(OrganizationMembership.user_id == user_id)
            .order_by(OrganizationMembership.joined_at, Organization.id)
            .limit(1)
        )
        return result.scalars().first()

    async def create_token_pair(
        self,
        user: User,
        organization: Organization,
        *,
        family_id: UUID | None = None,
    ) -> dict[str, Any]:
        # Refresh rotation keeps the same family so reuse of an old
        # token can revoke the family's current token too.
        family_id = family_id or uuid4()
        access_token = create_access_token(user.id, organization.id, family_id)
        refresh_token = str(uuid4())
        token_hash = hash_token(refresh_token)
        expires_at = datetime.now(UTC) + timedelta(days=settings.auth_refresh_token_expiry_days)

        token = RefreshToken(
            user_id=user.id,
            organization_id=organization.id,
            token_hash=token_hash,
            family_id=family_id,
            expires_at=expires_at,
        )
        self.session.add(token)
        await self.session.flush()

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": settings.auth_access_token_expiry_minutes * 60,
            "family_id": str(family_id),
        }

    async def refresh_token(self, token: str) -> dict[str, Any] | None:
        token_hash = hash_token(token)
        token_record = await self._get_refresh_token(token_hash)

        if token_record is None:
            return None
        if token_record.is_revoked:
            # Reuse of a rotated/revoked refresh token is a theft
            # signal: revoke the whole family.
            await self._revoke_family(token_record.family_id)
            audit_event(
                "auth.refresh",
                outcome="reuse_detected",
                actor_id=token_record.user_id,
                organization_id=token_record.organization_id,
            )
            return None
        if self._aware(token_record.expires_at) <= datetime.now(UTC):
            token_record.is_revoked = True
            token_record.revoked_at = datetime.now(UTC)
            audit_event(
                "auth.refresh",
                outcome="expired",
                actor_id=token_record.user_id,
                organization_id=token_record.organization_id,
            )
            return None

        family_id = token_record.family_id
        user = await self.get_user_by_id(token_record.user_id)
        org = await self._get_organization_by_id(token_record.organization_id)

        if user is None or not user.is_active or org is None:
            return None

        # Membership re-check: a removed member must not refresh forever.
        membership = await self.get_membership(user.id, org.id)
        if membership is None:
            await self._revoke_family(family_id)
            audit_event(
                "auth.refresh",
                outcome="membership_removed",
                actor_id=user.id,
                organization_id=org.id,
            )
            return None

        # Atomic rotation claim: exactly one concurrent refresh of this
        # token wins; the loser sees it revoked and the family is revoked
        # as reuse. Prevents two valid token pairs from one refresh token.
        claimed = await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.id == token_record.id, RefreshToken.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=datetime.now(UTC))
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            await self._revoke_family(family_id)
            return None
        await self.session.flush()
        audit_event(
            "auth.refresh",
            outcome="success",
            actor_id=user.id,
            organization_id=org.id,
        )
        return await self.create_token_pair(user, org, family_id=family_id)

    async def _get_organization_by_id(self, organization_id: UUID) -> Organization | None:
        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        return result.scalar_one_or_none()

    async def revoke_token(self, token: str) -> bool:
        token_hash = hash_token(token)
        token_record = await self._get_refresh_token(token_hash)
        if token_record is None:
            return False
        token_record.is_revoked = True
        token_record.revoked_at = datetime.now(UTC)
        return True

    async def _get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        return result.scalar_one_or_none()

    async def _revoke_family(self, family_id: UUID) -> int:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.family_id == family_id)
        )
        tokens = list(result.scalars().all())
        for t in tokens:
            t.is_revoked = True
            t.revoked_at = datetime.now(UTC)
        return len(tokens)

    # -- Password reset ------------------------------------------------
    async def request_password_reset(self, email: str) -> tuple[User, str] | None:
        """Create a reset token for an active user, else None.

        Callers must answer generically either way (no enumeration).
        Rate limited per user (PASSWORD_RESET_MAX_PER_HOUR); a new
        token invalidates every earlier unused one. Only the hash is
        stored; the raw token is returned for emailing and must never
        be logged or put in an API response.
        """
        user = await self.get_user_by_email(email)
        if user is None or not user.is_active:
            return None
        now = datetime.now(UTC)
        recent = await self.session.scalar(
            select(func.count())
            .select_from(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.created_at >= now - timedelta(hours=1),
            )
        )
        if recent is not None and recent >= max(settings.password_reset_max_per_hour, 0):
            audit_event(
                "auth.password_reset_request",
                outcome="rate_limited",
                actor_id=user.id,
            )
            return None
        await self.session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_token = secrets.token_urlsafe(32)
        self.session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=now
                + timedelta(minutes=max(settings.password_reset_token_expiry_minutes, 1)),
                created_at=now,
            )
        )
        await self.session.flush()
        audit_event("auth.password_reset_request", outcome="token_created", actor_id=user.id)
        return user, raw_token

    async def reset_password(self, raw_token: str, new_password: str) -> bool:
        """Consume a reset token and set a new password.

        Single-use claim is atomic; expired/reused/unknown tokens all
        return False with the same caller-facing error. On success all
        refresh-token sessions are revoked.
        """
        now = datetime.now(UTC)
        record = await self.session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw_token))
        )
        if record is None or record.used_at is not None:
            return False
        if self._aware(record.expires_at) <= now:
            return False
        claimed = await self.session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.id == record.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            return False
        user = await self.get_user_by_id(record.user_id)
        if user is None or not user.is_active:
            return False
        user.password_hash = await asyncio.to_thread(hash_password, new_password)
        user.updated_at = now
        await self.session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.is_revoked.is_(False),
            )
            .values(is_revoked=True, revoked_at=now)
        )
        await self.session.flush()
        audit_event("auth.password_reset", outcome="success", actor_id=user.id)
        return True

    async def get_membership(
        self, user_id: UUID, organization_id: UUID
    ) -> OrganizationMembership | None:
        result = await self.session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()


class OrganizationService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_membership(
        self, user_id: UUID, organization_id: UUID
    ) -> OrganizationMembership | None:
        result = await self.session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_organization(self, name: str, slug: str, owner_id: UUID) -> Organization:
        existing = await self._get_by_slug(slug)
        if existing is not None:
            raise OrganizationSlugTaken()

        org = Organization(name=name, slug=slug)
        self.session.add(org)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            await self.session.rollback()
            raise OrganizationSlugTaken() from exc

        membership = OrganizationMembership(
            user_id=owner_id,
            organization_id=org.id,
            role="owner",
        )
        self.session.add(membership)
        await self.session.flush()
        return org

    async def get_organization_by_id(self, organization_id: UUID) -> Organization | None:
        from sqlalchemy import select

        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        return result.scalar_one_or_none()

    async def get_organizations_for_user(self, user_id: UUID) -> list[OrganizationMembership]:
        from sqlalchemy import select

        result = await self.session.execute(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.organization))
            .where(OrganizationMembership.user_id == user_id)
        )
        return list(result.scalars().all())

    async def _get_by_slug(self, slug: str) -> Organization | None:
        from sqlalchemy import select

        result = await self.session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def check_permission(
        self,
        user_id: UUID,
        organization_id: UUID,
        required_role: str,
    ) -> bool:
        membership = await self.get_membership(user_id, organization_id)
        if membership is None:
            return False
        role_hierarchy = {"owner": 3, "admin": 2, "member": 1}
        return role_hierarchy.get(membership.role, 0) >= role_hierarchy.get(required_role, 0)
