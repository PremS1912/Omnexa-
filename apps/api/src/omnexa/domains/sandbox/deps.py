"""Sandbox domain dependencies."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.sandbox.repository import SandboxRepository
from omnexa.domains.sandbox.service import SandboxService


async def get_sandbox_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SandboxRepository:
    return SandboxRepository(session)


async def get_sandbox_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    sandbox_repo: Annotated[SandboxRepository, Depends(get_sandbox_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SandboxService:
    return SandboxService(session, sandbox_repo, settings=settings)


async def get_organization_id(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise ValueError("No organization context")
    return uuid.UUID(str(org_id))
