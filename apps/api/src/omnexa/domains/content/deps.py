"""Content Intelligence FastAPI dependencies (Phase 23)."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.ai_gateway.adapters import CloudProviderAdapter
from omnexa.domains.ai_gateway.protocol import TestProviderAdapter
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.content.service import ContentService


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


def get_gateway_service() -> GatewayService:
    """Dependency provider for GatewayService."""
    service = GatewayService()
    test_adapter = TestProviderAdapter()
    service.register(test_adapter)
    cloud_adapter = CloudProviderAdapter()
    service.register(cloud_adapter)
    return service


async def get_content_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    gateway_service: Annotated[GatewayService, Depends(get_gateway_service)],
) -> ContentService:
    """Dependency provider for ContentService."""
    return ContentService(session, gateway_service=gateway_service)
