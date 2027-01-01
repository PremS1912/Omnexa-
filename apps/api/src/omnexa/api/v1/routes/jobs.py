"""Jobs routes."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from starlette.requests import Request

from omnexa.domains.auth.deps import get_current_user, resolve_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.jobs.deps import get_jobs_service
from omnexa.domains.jobs.schemas import JobCreate, JobResponse, JobStatus
from omnexa.domains.jobs.service import USER_ENQUEUEABLE_JOB_TYPES, JobsService

router = APIRouter()


class JobListResponse(BaseModel):
    items: list[JobResponse]
    next_cursor: str | None = None
    has_more: bool


class JobCreateResponse(BaseModel):
    job_id: uuid.UUID
    status: JobStatus


@router.get("", response_model=JobListResponse)
async def list_jobs(
    request: Request,
    user: User = Depends(get_current_user),
    cursor: str | None = Query(None, description="Pagination cursor"),
    limit: int = Query(20, ge=1, le=100, description="Maximum items to return"),
    status: JobStatus | None = Query(None, description="Filter by job status"),
    type: str | None = Query(None, description="Filter by job type"),
    service: JobsService = Depends(get_jobs_service),
) -> JobListResponse:
    """List jobs with pagination and filtering."""
    org_id = await resolve_member_organization_id(request, user, service.session)

    # Fetch one extra row so has_more is truthful.
    jobs = await service.list_jobs(
        organization_id=org_id,
        cursor=cursor,
        limit=limit + 1,
        status=status,
        type=type,
    )

    has_more = len(jobs) > limit
    if has_more:
        jobs = jobs[:limit]

    next_cursor = (
        quote(f"{jobs[-1].created_at.isoformat()}|{jobs[-1].id}", safe="")
        if jobs and has_more
        else None
    )

    return JobListResponse(
        items=jobs,
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.post("", response_model=JobCreateResponse, status_code=202)
async def create_job(
    request: Request,
    user: User = Depends(get_current_user),
    job_create: JobCreate | None = None,
    service: JobsService = Depends(get_jobs_service),
) -> JobCreateResponse:
    """Create a new job."""
    org_id = await resolve_member_organization_id(request, user, service.session)

    if job_create is None or job_create.type not in USER_ENQUEUEABLE_JOB_TYPES:
        raise HTTPException(status_code=422, detail="Job type is not enqueueable")
    response = await service.create_job(
        organization_id=org_id,
        job_create=job_create,
        actor_user_id=user.id,
    )
    return JobCreateResponse(job_id=response.id, status=response.status)


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    request: Request,
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: JobsService = Depends(get_jobs_service),
) -> JobResponse:
    """Get a job by ID."""
    org_id = await resolve_member_organization_id(request, user, service.session)

    job = await service.get_job(
        organization_id=org_id,
        job_id=job_id,
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
