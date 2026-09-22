"""Integration API dependencies."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.integrations.service import IntegrationService


async def get_organization_id(request: Request) -> UUID:
    organization_id = getattr(request.state, "organization_id", None)
    if isinstance(organization_id, UUID):
        return organization_id
    if isinstance(organization_id, str):
        try:
            return UUID(organization_id)
        except ValueError as exc:
            raise ValueError("Organization context is invalid") from exc
    raise ValueError("Organization context is required")


async def get_integration_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationService:
    return IntegrationService(session)
