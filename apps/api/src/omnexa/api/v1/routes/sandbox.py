"""Sandbox API routes.

Every session operation is scoped to the organization in the caller's
access token: sessions belonging to another organization return 404, the
same as sessions that do not exist. Creating or executing a session is
additionally gated by the sandbox settings (fail-closed in production;
see ``Settings.sandbox_execution_allowed``). Cancel/destroy/get/list stay
available so owners can always inspect and clean up their sessions.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from starlette.requests import Request

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.sandbox.deps import get_organization_id, get_sandbox_service
from omnexa.domains.sandbox.schemas import (
    SandboxExecuteRequest,
    SandboxExecuteResponse,
    SandboxSessionCreate,
    SandboxSessionResponse,
    SandboxStatusResponse,
)
from omnexa.domains.sandbox.service import SandboxService

router = APIRouter(tags=["Sandbox"])


@router.get("/status", response_model=SandboxStatusResponse)
async def sandbox_status(
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> SandboxStatusResponse:
    """Gate state and isolation mechanisms actually active on this host.

    Authenticated like every sandbox route. Mechanisms are probed by
    running a trivial program through the real isolation stack (cached
    for five minutes); when execution is gated off nothing is spawned
    and mechanisms are reported as unprobed.
    """
    return SandboxStatusResponse.model_validate(await service.status())


@router.post("/sessions", response_model=SandboxSessionResponse, status_code=201)
async def create_session(
    data: SandboxSessionCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> SandboxSessionResponse:
    org_id = await get_organization_id(request, user, service.session)
    session = await service.create_session(org_id, data)
    return SandboxSessionResponse.model_validate(session)


@router.get("/sessions/{session_id}", response_model=SandboxSessionResponse)
async def get_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> SandboxSessionResponse:
    org_id = await get_organization_id(request, user, service.session)
    session = await service.get_session(session_id, org_id)
    return SandboxSessionResponse.model_validate(session)


@router.get("/sessions", response_model=list[SandboxSessionResponse])
async def list_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    limit: int = Query(20, ge=1, le=100),
    service: SandboxService = Depends(get_sandbox_service),
) -> list[SandboxSessionResponse]:
    org_id = await get_organization_id(request, user, service.session)
    sessions = await service.list_sessions(org_id, limit=limit)
    return [SandboxSessionResponse.model_validate(s) for s in sessions]


@router.post("/sessions/{session_id}/execute", response_model=SandboxExecuteResponse)
async def execute_session(
    session_id: uuid.UUID,
    data: SandboxExecuteRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> SandboxExecuteResponse:
    org_id = await get_organization_id(request, user, service.session)
    result = await service.execute(session_id, data, org_id)
    return SandboxExecuteResponse.model_validate(result)


@router.post("/sessions/{session_id}/cancel")
async def cancel_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> dict[str, Any]:
    org_id = await get_organization_id(request, user, service.session)
    result = await service.cancel(session_id, org_id)
    return {"cancelled": result}


@router.delete("/sessions/{session_id}")
async def destroy_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: SandboxService = Depends(get_sandbox_service),
) -> dict[str, Any]:
    org_id = await get_organization_id(request, user, service.session)
    result = await service.destroy(session_id, org_id)
    return {"destroyed": result}
