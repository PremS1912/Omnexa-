"""Jobs domain dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_auth_service, get_member_organization_id
from omnexa.domains.auth.service import AuthService
from omnexa.domains.jobs.repository import JobsRepository
from omnexa.domains.jobs.service import JobsService


async def get_jobs_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> JobsRepository:
    return JobsRepository(session)


async def get_jobs_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> JobsService:
    return JobsService(session)


get_jobs_organization_id = get_member_organization_id
get_organization_id = get_member_organization_id
