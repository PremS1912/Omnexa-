"""Model registry service."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.models.capabilities import Capability
from omnexa.domains.models.exceptions import (
    ModelDisabled,
    ModelNotRegistered,
    ProviderNotFound,
)
from omnexa.domains.models.schemas import ModelResponse, ProviderResponse
from omnexa.domains.models.service import ModelService, ProviderService


class RegistryService:
    """Model Registry — resolves models, checks capabilities."""

    def __init__(self, session: AsyncSession):
        self.model_service = ModelService(session)
        self.provider_service = ProviderService(session)

    async def register_provider(self, provider_create: Any) -> ProviderResponse:
        from omnexa.domains.models.schemas import ProviderCreate

        return await self.provider_service.create(ProviderCreate.model_validate(provider_create))

    async def register_model(self, model_create: Any) -> ModelResponse:
        from omnexa.domains.models.schemas import ModelCreate

        return await self.model_service.create(ModelCreate.model_validate(model_create))

    async def get_provider(self, provider_id: UUID) -> ProviderResponse | None:
        return await self.provider_service.get_by_id(provider_id)

    async def get_model(self, model_id: UUID) -> ModelResponse | None:
        return await self.model_service.get_by_id(model_id)

    async def list_models(self, *, limit: int = 50) -> list[ModelResponse]:
        return await self.model_service.list(limit=limit)

    async def list_active_models(self, *, limit: int = 50) -> list[ModelResponse]:
        models = await self.model_service.list(limit=limit)
        return [m for m in models if m.is_active]

    async def list_providers(self, *, limit: int = 50) -> list[ProviderResponse]:
        return await self.provider_service.list(limit=limit)

    async def resolve_by_canonical_id(self, canonical_id: str) -> ModelResponse:
        model = await self.model_service.get_by_canonical_id(canonical_id)
        if model is None:
            raise ModelNotRegistered(canonical_id=canonical_id)
        if not model.is_active:
            raise ModelDisabled(canonical_id=canonical_id)
        return model

    async def resolve_by_provider_model(
        self, provider_name: str, model_identifier: str
    ) -> ModelResponse:
        provider = await self.provider_service.get_by_name(provider_name)
        if provider is None:
            raise ProviderNotFound(name=provider_name)
        model = await self.model_service.get_by_canonical_id(model_identifier)
        if model is None:
            raise ModelNotRegistered(canonical_id=model_identifier)
        if not model.is_active:
            raise ModelDisabled(canonical_id=model_identifier)
        return model

    def has_capability(self, model: ModelResponse, capability: str) -> bool:
        if not Capability.validate(capability) and capability not in (model.capabilities or {}):
            return False
        direct_attrs = {
            "chat": model.supports_chat,
            "streaming": model.supports_streaming,
            "tools": model.supports_tools,
            "vision": model.supports_vision,
            "reasoning": model.supports_reasoning,
        }
        if capability in direct_attrs:
            return direct_attrs[capability]
        capabilities = model.capabilities or {}
        return bool(capabilities.get(capability, False))
