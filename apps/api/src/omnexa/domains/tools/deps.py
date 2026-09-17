"""Tools domain dependencies."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.service import ToolsService


async def get_tool_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ToolRepository:
    return ToolRepository(session)


async def get_tools_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
    tool_repo: Annotated[ToolRepository, Depends(get_tool_repository)],
) -> ToolsService:
    return ToolsService(session, auth_user, tool_repo)


async def get_organization_id(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, 'organization_id', None)
    if org_id is None:
        raise ValueError('No organization context')
    return uuid.UUID(org_id)
