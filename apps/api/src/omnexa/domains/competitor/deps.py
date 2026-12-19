"""Competitor and Market Intelligence FastAPI dependencies."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user, resolve_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.competitor.service import CompetitorService


async def get_organization_id(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UUID:
    """Organization for this request, verified against the user's memberships.

    ``X-Organization-ID`` may select among organizations the user belongs
    to; it never grants access to an organization they are not a member of.
    """
    return await resolve_member_organization_id(request, user, session)


async def get_competitor_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CompetitorService:
    """Dependency provider for CompetitorService."""
    return CompetitorService(session)
