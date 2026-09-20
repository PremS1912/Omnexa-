"""FastAPI dependencies for Model Routing (Phase 25)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.routing.repository import RoutingRepository
from omnexa.domains.routing.service import RoutingService


async def get_organization_id(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
) -> UUID:
    """Extract and validate organization ID from request state or headers."""
    org_header = request.headers.get('X-Organization-ID')
    if org_header:
        try:
            return UUID(org_header)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Invalid organization ID format',
            ) from exc

    organization_id = getattr(request.state, 'organization_id', None)
    if isinstance(organization_id, UUID):
        return organization_id
    if isinstance(organization_id, str):
        try:
            return UUID(organization_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Invalid organization ID format',
            ) from exc
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail='Organization context is required',
    )


async def get_routing_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RoutingRepository:
    return RoutingRepository(session)


async def get_routing_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RoutingService:
    return RoutingService(session)
