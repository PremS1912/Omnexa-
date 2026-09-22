"""Auth repositories."""

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import (
    Organization,
    OrganizationMembership,
    RefreshToken,
    User,
)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: UUID) -> User | None:
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()


class OrganizationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, organization_id: UUID) -> Organization | None:
        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        result = await self.session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()


class MembershipRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: UUID, organization_id: UUID) -> OrganizationMembership | None:
        result = await self.session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_user(self, user_id: UUID) -> list[OrganizationMembership]:
        result = await self.session.execute(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user_id)
        )
        return list(result.scalars().all())


class TokenRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        return result.scalar_one_or_none()

    async def get_by_family(self, family_id: UUID) -> list[RefreshToken]:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.family_id == family_id)
        )
        return list(result.scalars().all())

    async def revoke(self, token_id: UUID) -> bool:
        result = await self.session.execute(select(RefreshToken).where(RefreshToken.id == token_id))
        token = result.scalar_one_or_none()
        if token is None:
            return False
        token.is_revoked = True
        token.revoked_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        return True

    async def revoke_family(self, family_id: UUID) -> int:
        result = await self.session.execute(
            select(RefreshToken).where(RefreshToken.family_id == family_id)
        )
        tokens = list(result.scalars().all())
        for token in tokens:
            token.is_revoked = True
            token.revoked_at = __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            )
        return len(tokens)
