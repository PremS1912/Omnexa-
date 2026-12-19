"""Tools domain dependencies."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user, get_member_organization_id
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


# Central membership-verified tenant resolver (see auth.deps).
get_organization_id = get_member_organization_id
