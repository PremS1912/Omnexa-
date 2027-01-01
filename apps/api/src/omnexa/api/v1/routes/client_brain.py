"""Client Brain API routes.

Mount with prefix ``/client-brain`` (parent router owns mounting).
Every route is scoped to the caller's membership-verified organisation.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.client_brain.schemas import (
    CalendarRequest,
    CalendarResponse,
    ClientBrainResponse,
    ContextPackResponse,
    CreatorItemKind,
    CreatorItemPatchRequest,
    CreatorItemResponse,
    CreatorItemsResponse,
    ExportResponse,
    MetricsRequest,
    MetricsResponse,
    ProfileUpsertRequest,
    PublishRequest,
    StrategyResponse,
)
from omnexa.domains.client_brain.service import ClientBrainError, ClientBrainService
from omnexa.domains.memory.deps import get_organization_id

router = APIRouter(tags=["Client Brain"])


async def get_client_brain_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ClientBrainService:
    return ClientBrainService(session)


OrgId = Annotated[uuid.UUID, Depends(get_organization_id)]
Service = Annotated[ClientBrainService, Depends(get_client_brain_service)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _raise(error: ClientBrainError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.as_detail())


@router.get("", response_model=ClientBrainResponse)
async def get_client_brain(user: CurrentUser, organization_id: OrgId, service: Service) -> Any:
    return await service.get_state(organization_id)


@router.put("", response_model=ClientBrainResponse)
async def put_client_brain(
    data: ProfileUpsertRequest, user: CurrentUser, organization_id: OrgId, service: Service
) -> Any:
    return await service.upsert_profile(organization_id, data)


@router.get("/context-pack", response_model=ContextPackResponse)
async def get_context_pack(user: CurrentUser, organization_id: OrgId, service: Service) -> Any:
    return await service.context_pack(organization_id)


@router.post(
    "/creator/strategy",
    response_model=StrategyResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_creator_strategy(
    user: CurrentUser, organization_id: OrgId, service: Service
) -> Any:
    try:
        return await service.create_strategy(organization_id)
    except ClientBrainError as error:
        raise _raise(error) from error


@router.post(
    "/creator/calendar",
    response_model=CalendarResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_creator_calendar(
    data: CalendarRequest, user: CurrentUser, organization_id: OrgId, service: Service
) -> Any:
    try:
        return await service.create_calendar(organization_id, data)
    except ClientBrainError as error:
        raise _raise(error) from error


@router.get("/creator/items", response_model=CreatorItemsResponse)
async def list_creator_items(
    user: CurrentUser,
    organization_id: OrgId,
    service: Service,
    kind: Annotated[CreatorItemKind | None, Query()] = None,
) -> Any:
    return await service.list_items(organization_id, kind.value if kind else None)


@router.patch("/creator/items/{item_id}", response_model=CreatorItemResponse)
async def patch_creator_item(
    item_id: uuid.UUID,
    data: CreatorItemPatchRequest,
    user: CurrentUser,
    organization_id: OrgId,
    service: Service,
) -> Any:
    try:
        return await service.patch_item(organization_id, item_id, data)
    except ClientBrainError as error:
        raise _raise(error) from error


@router.get("/creator/export", response_model=ExportResponse)
async def export_creator_pack(user: CurrentUser, organization_id: OrgId, service: Service) -> Any:
    return await service.export_pack(organization_id)


@router.post(
    "/creator/metrics",
    response_model=MetricsResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_creator_metrics(
    data: MetricsRequest, user: CurrentUser, organization_id: OrgId, service: Service
) -> Any:
    try:
        return await service.record_metrics(organization_id, data)
    except ClientBrainError as error:
        raise _raise(error) from error


@router.post("/creator/publish")
async def publish_creator_item(
    data: PublishRequest, user: CurrentUser, organization_id: OrgId, service: Service
) -> Any:
    # Honestly blocked until Meta/Instagram OAuth exists — never faked.
    try:
        return await service.publish(organization_id, data.item_id)
    except ClientBrainError as error:
        raise _raise(error) from error
