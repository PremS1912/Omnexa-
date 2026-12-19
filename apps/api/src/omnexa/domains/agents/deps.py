"""Agents domain dependencies."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session, get_session_factory
from omnexa.domains.agents.orchestrator import AgentOrchestrator
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User


async def get_agent_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AgentRepository:
    return AgentRepository(session)


async def get_agents_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
    agent_repo: Annotated[AgentRepository, Depends(get_agent_repository)],
) -> AgentsService:
    return AgentsService(session, auth_user, agent_repo)


async def get_organization_id(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise ValueError("No organization context")
    return uuid.UUID(org_id)


async def get_agent_orchestrator(
    session: Annotated[AsyncSession, Depends(get_session)],
    service: Annotated[AgentsService, Depends(get_agents_service)],
    agent_repo: Annotated[AgentRepository, Depends(get_agent_repository)],
) -> AgentOrchestrator:
    return AgentOrchestrator(session, service, agent_repo, get_session_factory())
