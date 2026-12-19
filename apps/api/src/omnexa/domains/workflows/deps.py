"""FastAPI dependencies for Workflow Automation (Phase 24)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user, resolve_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.workflows.engine import WorkflowEngine
from omnexa.domains.workflows.repository import WorkflowRepository
from omnexa.domains.workflows.service import WorkflowService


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


async def get_workflow_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkflowRepository:
    """Dependency provider for WorkflowRepository."""
    return WorkflowRepository(session)


async def get_workflow_engine(
    session: Annotated[AsyncSession, Depends(get_session)],
    repository: Annotated[WorkflowRepository, Depends(get_workflow_repository)],
) -> WorkflowEngine:
    """Dependency provider for WorkflowEngine."""
    return WorkflowEngine(session, repository=repository)


async def get_workflow_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    repository: Annotated[WorkflowRepository, Depends(get_workflow_repository)],
    engine: Annotated[WorkflowEngine, Depends(get_workflow_engine)],
) -> WorkflowService:
    """Dependency provider for WorkflowService."""
    return WorkflowService(session, repository=repository, engine=engine)
