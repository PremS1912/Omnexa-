"""Agents domain dependencies."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import get_settings
from omnexa.db.session import get_session, get_session_factory
from omnexa.domains.agents.orchestrator import AgentOrchestrator
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.ai_gateway.service import select_gateway_from_settings
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.service import ToolsService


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
    # P13: real loop wiring — tool registry + AI gateway from AI_PROVIDER /
    # AI_MODEL configuration (fail-closed in production without a real
    # provider; see ai_gateway.service.select_gateway).
    settings = get_settings()
    selection = select_gateway_from_settings(settings)
    return AgentsService(
        session,
        auth_user,
        agent_repo,
        tools_service=ToolsService(session, auth_user, ToolRepository(session)),
        gateway=selection.service,
        provider_name=selection.provider or None,
        model_name=selection.model or None,
        app_env=settings.app_env,
        provider_error="" if selection.configured else selection.reason,
        # P25: the org routing policy selects the model for agent runs.
        routing_role="reasoning",
    )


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
