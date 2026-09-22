"""Auth service."""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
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
    Organization,
    OrganizationMembership,
    RefreshToken,
    User,
)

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


class AuthService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def create_user(
        self,
        email: str,
        password: str,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> User:
        existing = await self.get_user_by_email(email)
        if existing is not None:
            raise UserAlreadyExists()

        user = User(
            email=email.lower(),
            password_hash=hash_password(password),
            first_name=first_name,
            last_name=last_name,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def authenticate(self, email: str, password: str) -> dict[str, Any] | None:
        user = await self.get_user_by_email(email)
        if user is None or not user.is_active:
            return None
        if not verify_password(password, user.password_hash):
            return None

        org = await self._get_personal_organization(user.id)
        if org is None:
            return None

        return await self.create_token_pair(user, org)

    async def _get_personal_organization(self, user_id: UUID) -> Organization | None:
        result = await self.session.execute(
            select(Organization)
            .join(OrganizationMembership)
            .where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.role == "owner",
            )
        )
        return result.scalar_one_or_none()

    async def create_token_pair(self, user: User, organization: Organization) -> dict[str, Any]:
        family_id = uuid4()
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

        if token_record is None or token_record.is_revoked:
            return None

        family_id = token_record.family_id
        user = await self.get_user_by_id(token_record.user_id)
        org = await self._get_organization_by_id(token_record.organization_id)

        if user is None or org is None:
            return None

        await self._revoke_family(family_id)
        return await self.create_token_pair(user, org)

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
        await self.session.flush()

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
