"""Content Intelligence FastAPI dependencies (Phase 23)."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.ai_gateway.service import GatewayService, build_gateway_service
from omnexa.domains.auth.deps import get_current_user, resolve_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.content.service import ContentService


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


def get_gateway_service() -> GatewayService:
    """Gateway wired from settings (production fails closed, no fakes)."""
    return build_gateway_service()


async def get_content_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    gateway_service: Annotated[GatewayService, Depends(get_gateway_service)],
) -> ContentService:
    """Dependency provider for ContentService."""
    return ContentService(session, gateway_service=gateway_service)
