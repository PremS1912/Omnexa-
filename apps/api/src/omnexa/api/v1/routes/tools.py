"""Tools API routes."""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.requests import Request

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.tools.deps import get_organization_id, get_tools_service
from omnexa.domains.tools.exceptions import ToolApprovalRequired
from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.schemas import (
    ExecuteByNameRequest,
    ExecuteToolRequest,
    ExecuteToolResponse,
    ToolCreate,
    ToolResponse,
    ToolUpdate,
)
from omnexa.domains.tools.service import ToolsService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Tools"])


@router.post("", response_model=ToolResponse, status_code=201)
async def create_tool(
    request: Request,
    tool_create: ToolCreate,
    user: User = Depends(get_current_user),
    service: ToolsService = Depends(get_tools_service),
) -> Tool:
    org_id = await get_organization_id(request, user, service.session)
    return await service.create_tool(org_id, tool_create)


@router.get("", response_model=list[ToolResponse])
async def list_tools(
    request: Request,
    user: User = Depends(get_current_user),
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    service: ToolsService = Depends(get_tools_service),
) -> list[Tool]:
    org_id = await get_organization_id(request, user, service.session)
    tools = await service.list_tools(org_id, limit=limit, cursor=cursor)
    return tools


@router.get("/{tool_id}", response_model=ToolResponse)
async def get_tool(
    tool_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: ToolsService = Depends(get_tools_service),
) -> Tool | None:
    org_id = await get_organization_id(request, user, service.session)
    tool = await service.get_tool(org_id, tool_id)
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.patch("/{tool_id}", response_model=ToolResponse)
async def update_tool(
    tool_id: uuid.UUID,
    request: Request,
    tool_update: ToolUpdate,
    user: User = Depends(get_current_user),
    service: ToolsService = Depends(get_tools_service),
) -> Tool | None:
    org_id = await get_organization_id(request, user, service.session)
    tool = await service.update_tool(org_id, tool_id, tool_update)
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.post("/execute", response_model=ExecuteToolResponse)
async def execute_tool(
    request: Request,
    execute_req: ExecuteToolRequest,
    user: User = Depends(get_current_user),
    service: ToolsService = Depends(get_tools_service),
) -> ExecuteToolResponse:
    org_id = await get_organization_id(request, user, service.session)
    try:
        return await service.execute_tool(org_id, execute_req)
    except ToolApprovalRequired as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=403, detail=getattr(exc, "message", "Request could not be completed")
        ) from exc


@router.post("/execute/by-name", response_model=ExecuteToolResponse)
async def execute_tool_by_name(
    request: Request,
    execute_req: ExecuteByNameRequest,
    user: User = Depends(get_current_user),
    service: ToolsService = Depends(get_tools_service),
) -> ExecuteToolResponse:
    org_id = await get_organization_id(request, user, service.session)
    exec_req = ExecuteToolRequest(
        tool_name=execute_req.tool_name,
        arguments=execute_req.arguments,
        agent_id=execute_req.agent_id,
    )
    try:
        return await service.execute_tool(org_id, exec_req)
    except ToolApprovalRequired as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=403, detail=getattr(exc, "message", "Request could not be completed")
        ) from exc
