"""Browser / computer-use API routes (Phase 15).

Read actions execute immediately on an allowlisted session; external
actions (click/type/submit/download) are recorded as ``pending_approval``
(202) and run only after an explicit approve call for that invocation.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.browser.deps import get_browser_service, get_organization_id
from omnexa.domains.browser.schemas import (
    BrowserActionRequest,
    BrowserActionResponse,
    BrowserSessionCreate,
    BrowserSessionResponse,
    BrowserToolResponse,
    BrowserToolsRegisterResponse,
)
from omnexa.domains.browser.service import BrowserService
from omnexa.domains.browser.tools import BROWSER_TOOLS, EXTERNAL
from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.repository import ToolRepository

router = APIRouter(tags=["Browser"])


@router.get("/tools", response_model=list[BrowserToolResponse])
async def list_browser_tools(
    user: User = Depends(get_current_user),
) -> list[BrowserToolResponse]:
    return [
        BrowserToolResponse(
            name=tool.name,
            action_type=tool.action_type,
            description=tool.description,
            risk_class=tool.risk_class,
            requires_approval=tool.requires_approval,
            input_schema=tool.input_schema,
            output_schema=tool.output_schema,
        )
        for tool in BROWSER_TOOLS
    ]


@router.post("/tools/register", response_model=BrowserToolsRegisterResponse)
async def register_browser_tools(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BrowserToolsRegisterResponse:
    """Register the browser.* definitions in the existing tool registry."""
    org_id = await get_organization_id(request, user, session)
    repo = ToolRepository(session)
    registered: list[str] = []
    already_registered: list[str] = []
    for definition in BROWSER_TOOLS:
        # Tool names are unique per organization (migration 0026).
        existing = (
            await session.execute(
                select(Tool).where(Tool.organization_id == org_id, Tool.name == definition.name)
            )
        ).scalar_one_or_none()
        if existing is not None:
            already_registered.append(definition.name)
            continue
        await repo.create(
            Tool(
                organization_id=org_id,
                name=definition.name,
                display_name=definition.name,
                description=definition.description,
                input_schema=definition.input_schema,
                output_schema=definition.output_schema,
                tool_category="browser",
                required_permission="browser.use",
                is_destructive=False,
                is_external=definition.risk_class == EXTERNAL,
                is_enabled=True,
            )
        )
        registered.append(definition.name)
    return BrowserToolsRegisterResponse(
        registered=registered, already_registered=already_registered
    )


@router.post(
    "/sessions", response_model=BrowserSessionResponse, status_code=status.HTTP_201_CREATED
)
async def create_session(
    data: BrowserSessionCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserSessionResponse:
    org_id = await get_organization_id(request, user, service.session)
    browser_session = await service.create_session(org_id, data)
    return BrowserSessionResponse.model_validate(browser_session)


@router.get("/sessions", response_model=list[BrowserSessionResponse])
async def list_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    limit: int = Query(20, ge=1, le=100),
    service: BrowserService = Depends(get_browser_service),
) -> list[BrowserSessionResponse]:
    org_id = await get_organization_id(request, user, service.session)
    sessions = await service.list_sessions(org_id, limit=limit)
    return [BrowserSessionResponse.model_validate(s) for s in sessions]


@router.get("/sessions/{session_id}", response_model=BrowserSessionResponse)
async def get_session_route(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserSessionResponse:
    org_id = await get_organization_id(request, user, service.session)
    browser_session = await service.get_session(org_id, session_id)
    return BrowserSessionResponse.model_validate(browser_session)


@router.post("/sessions/{session_id}/close", response_model=BrowserSessionResponse)
async def close_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserSessionResponse:
    org_id = await get_organization_id(request, user, service.session)
    browser_session = await service.close_session(org_id, session_id)
    return BrowserSessionResponse.model_validate(browser_session)


@router.post("/sessions/{session_id}/actions", response_model=BrowserActionResponse)
async def request_action(
    session_id: uuid.UUID,
    data: BrowserActionRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserActionResponse:
    org_id = await get_organization_id(request, user, service.session)
    action = await service.request_action(org_id, session_id, data)
    response.status_code = (
        status.HTTP_202_ACCEPTED if action.status == "pending_approval" else status.HTTP_201_CREATED
    )
    return BrowserActionResponse.model_validate(action)


@router.get("/sessions/{session_id}/actions", response_model=list[BrowserActionResponse])
async def list_actions(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    service: BrowserService = Depends(get_browser_service),
) -> list[BrowserActionResponse]:
    org_id = await get_organization_id(request, user, service.session)
    actions = await service.list_actions(org_id, session_id, limit=limit)
    return [BrowserActionResponse.model_validate(a) for a in actions]


@router.post(
    "/sessions/{session_id}/actions/{action_id}/approve",
    response_model=BrowserActionResponse,
)
async def approve_action(
    session_id: uuid.UUID,
    action_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserActionResponse:
    org_id = await get_organization_id(request, user, service.session)
    action = await service.approve_action(org_id, session_id, action_id)
    return BrowserActionResponse.model_validate(action)


@router.post(
    "/sessions/{session_id}/actions/{action_id}/deny",
    response_model=BrowserActionResponse,
)
async def deny_action(
    session_id: uuid.UUID,
    action_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: BrowserService = Depends(get_browser_service),
) -> BrowserActionResponse:
    org_id = await get_organization_id(request, user, service.session)
    action = await service.deny_action(org_id, session_id, action_id)
    return BrowserActionResponse.model_validate(action)
