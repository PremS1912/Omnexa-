"""SEO API dependencies."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.seo.repository import SEORepository
from omnexa.domains.seo.service import SEOService


async def get_organization_id(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> UUID:
    organization_id = getattr(request.state, 'organization_id', None)
    if isinstance(organization_id, UUID):
        return organization_id
    if isinstance(organization_id, str):
        try:
            return UUID(organization_id)
        except ValueError as exc:
            raise ValueError('Organization context is invalid') from exc
    raise ValueError('Organization context is required')


async def get_seo_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SEORepository:
    return SEORepository(session)


async def get_seo_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SEOService:
    return SEOService(session)
