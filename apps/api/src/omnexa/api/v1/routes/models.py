"""Models routes."""

import uuid as uuid_mod
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from starlette.requests import Request

from omnexa.domains.auth.deps import get_current_user, require_platform_admin
from omnexa.domains.auth.models import User
from omnexa.domains.models.deps import get_model_service
from omnexa.domains.models.exceptions import ModelAlreadyExists
from omnexa.domains.models.schemas import ModelCreate, ModelResponse, ModelUpdate
from omnexa.domains.models.service import ModelService

router = APIRouter(tags=["Models"])


class ModelRequest(BaseModel):
    provider_id: uuid_mod.UUID
    canonical_id: str
    display_name: str
    description: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool = False
    supports_tools: bool = False
    supports_vision: bool = False
    supports_reasoning: bool = False
    capabilities: dict[str, Any] | None = None
    input_modalities: list[str] | None = None
    output_modalities: list[str] | None = None


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_model(
    request: Request,
    body: ModelRequest,
    user: User = Depends(require_platform_admin),
    service: ModelService = Depends(get_model_service),
) -> ModelResponse:
    try:
        return await service.create(
            model_create=ModelCreate(
                provider_id=body.provider_id,
                canonical_id=body.canonical_id,
                display_name=body.display_name,
                description=body.description,
                context_window=body.context_window,
                max_output_tokens=body.max_output_tokens,
                supports_streaming=body.supports_streaming,
                supports_tools=body.supports_tools,
                supports_vision=body.supports_vision,
                supports_reasoning=body.supports_reasoning,
                capabilities=body.capabilities,
                input_modalities=body.input_modalities,
                output_modalities=body.output_modalities,
            )
        )
    except ModelAlreadyExists as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Model already exists",
        ) from exc


@router.get("", response_model=list[ModelResponse])
async def list_models(
    request: Request,
    user: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
) -> list[ModelResponse]:
    return await service.list()


@router.get("/{model_id}")
async def get_model(
    request: Request,
    model_id: uuid_mod.UUID,
    user: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
) -> ModelResponse:
    model = await service.get_by_id(model_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return model


@router.get("/canonical/{canonical_id:path}")
async def resolve_model(
    request: Request,
    canonical_id: str,
    user: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
) -> ModelResponse:
    model = await service.get_by_canonical_id(canonical_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not registered")
    if not model.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Model is disabled")
    return model


@router.patch("/{model_id}")
async def update_model(
    request: Request,
    model_id: uuid_mod.UUID,
    body: dict[str, Any],
    user: User = Depends(require_platform_admin),
    service: ModelService = Depends(get_model_service),
) -> ModelResponse:
    model = await service.get_by_id(model_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    update = ModelUpdate.model_validate(body)
    result = await service.update(model_id, update)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return result
