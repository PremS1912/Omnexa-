"""Providers routes."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from starlette.requests import Request

from omnexa.domains.auth.deps import get_current_user, require_platform_admin
from omnexa.domains.auth.models import User
from omnexa.domains.models.deps import get_provider_service
from omnexa.domains.models.exceptions import ProviderAlreadyExists
from omnexa.domains.models.schemas import ProviderCreate, ProviderResponse, ProviderUpdate
from omnexa.domains.models.service import ProviderService

router = APIRouter(tags=["Providers"])


class ProviderRequest(BaseModel):
    name: str
    display_name: str
    description: str | None = None
    metadata: dict[str, Any] | None = None


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_provider(
    request: Request,
    body: ProviderRequest,
    user: User = Depends(require_platform_admin),
    service: ProviderService = Depends(get_provider_service),
) -> ProviderResponse:
    try:
        return await service.create(
            provider_create=ProviderCreate(
                name=body.name,
                display_name=body.display_name,
                description=body.description,
                metadata=body.metadata,
            )
        )
    except ProviderAlreadyExists as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Provider already exists",
        ) from exc


@router.get("", response_model=list[ProviderResponse])
async def list_providers(
    request: Request,
    user: User = Depends(get_current_user),
    service: ProviderService = Depends(get_provider_service),
) -> list[ProviderResponse]:
    return await service.list()


@router.get("/{provider_id}")
async def get_provider(
    request: Request,
    provider_id: UUID,
    user: User = Depends(get_current_user),
    service: ProviderService = Depends(get_provider_service),
) -> ProviderResponse:
    provider = await service.get_by_id(provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return provider


@router.patch("/{provider_id}")
async def update_provider(
    request: Request,
    provider_id: UUID,
    body: ProviderUpdate,
    user: User = Depends(require_platform_admin),
    service: ProviderService = Depends(get_provider_service),
) -> ProviderResponse:
    result = await service.update(provider_id, body)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return result
