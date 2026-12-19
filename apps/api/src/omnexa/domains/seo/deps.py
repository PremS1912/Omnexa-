"""SEO API dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_member_organization_id
from omnexa.domains.seo.repository import SEORepository
from omnexa.domains.seo.service import SEOService


async def get_seo_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SEORepository:
    return SEORepository(session)


async def get_seo_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SEOService:
    return SEOService(session)


# Central membership-verified tenant resolver (see auth.deps).
get_organization_id = get_member_organization_id
