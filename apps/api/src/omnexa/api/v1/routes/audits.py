"""Website audit API routes.

Mount with ``prefix="/audits"`` (coordinator wires the router):
``POST /audits`` runs an audit and returns the report (201),
``GET /audits`` lists the organisation's reports newest first,
``GET /audits/{id}`` returns one report. Auth + organisation scoping
match the RAG routes: the organisation comes from the access token or
a membership-verified ``X-Organization-ID`` header.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.audit.fetcher import AuditFetchError
from omnexa.domains.audit.schemas import AuditCreateRequest, AuditListResponse, AuditReport
from omnexa.domains.audit.service import AuditNotFound, AuditService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.files.deps import get_organization_id

router = APIRouter(tags=["Audits"])


async def get_audit_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditService:
    return AuditService(session)


@router.post("", response_model=AuditReport, status_code=status.HTTP_201_CREATED)
async def create_audit(
    data: AuditCreateRequest,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: AuditService = Depends(get_audit_service),
) -> AuditReport:
    try:
        audit = await service.create_audit(organization_id, data.url)
    except AuditFetchError as exc:
        # Blocked (SSRF guard) URLs are a client error and store
        # nothing; unreachable public sites return a failed report.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.message
        ) from exc
    return AuditReport.model_validate(audit)


@router.get("", response_model=AuditListResponse)
async def list_audits(
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: AuditService = Depends(get_audit_service),
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditListResponse:
    audits = await service.list_audits(organization_id, limit=limit)
    return AuditListResponse(items=[AuditReport.model_validate(a) for a in audits])


@router.get("/{audit_id}", response_model=AuditReport)
async def get_audit(
    audit_id: uuid.UUID,
    organization_id: Annotated[uuid.UUID, Depends(get_organization_id)],
    user: User = Depends(get_current_user),
    service: AuditService = Depends(get_audit_service),
) -> AuditReport:
    try:
        audit = await service.get_audit(organization_id, audit_id)
    except AuditNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website audit not found."
        ) from exc
    return AuditReport.model_validate(audit)
