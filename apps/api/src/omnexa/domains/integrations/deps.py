"""Integration API dependencies."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_member_organization_id
from omnexa.domains.integrations.service import IntegrationService


async def get_integration_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationService:
    return IntegrationService(session)


# Central membership-verified tenant resolver (see auth.deps).
get_organization_id = get_member_organization_id
