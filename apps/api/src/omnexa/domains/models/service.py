"""Provider and model domain services."""

from __future__ import annotations

import json as json_mod
from typing import List
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.models.exceptions import (
    ModelAlreadyExists,
    ProviderAlreadyExists,
    ProviderNotFound,
)
from omnexa.domains.models.models import Model, Provider
from omnexa.domains.models.repository import ModelRepository, ProviderRepository
from omnexa.domains.models.schemas import (
    ModelCreate,
    ModelResponse,
    ModelUpdate,
    ProviderCreate,
    ProviderResponse,
    ProviderUpdate,
)


class ProviderService:
    def __init__(self, session: AsyncSession):
        self.repository = ProviderRepository(session)

    async def create(self, provider_create: ProviderCreate) -> ProviderResponse:
        existing = await self.repository.get_by_name(provider_create.name)
        if existing is not None:
            raise ProviderAlreadyExists()
        provider = Provider(
            name=provider_create.name,
            display_name=provider_create.display_name,
            description=provider_create.description,
        )
        if provider_create.metadata:
            provider.metadata_json = json_mod.dumps(provider_create.metadata)
        created = await self.repository.create(provider)
        return ProviderResponse.model_validate(created)

    async def get_by_id(self, provider_id: UUID) -> ProviderResponse | None:
        provider = await self.repository.get_by_id(provider_id)
        if provider is None:
            return None
        return ProviderResponse.model_validate(provider)

    async def get_by_name(self, name: str) -> ProviderResponse | None:
        provider = await self.repository.get_by_name(name)
        if provider is None:
            return None
        return ProviderResponse.model_validate(provider)

    async def list(self, *, limit: int = 50) -> list[ProviderResponse]:
        providers = await self.repository.list(limit=limit)
        return [ProviderResponse.model_validate(p) for p in providers]

    async def update(
        self, provider_id: UUID, provider_update: ProviderUpdate | None = None
    ) -> ProviderResponse | None:
        provider = await self.repository.get_by_id(provider_id)
        if provider is None:
            return None
        if provider_update:
            update_data = provider_update.model_dump(exclude_unset=True)
            for key, value in update_data.items():
                if key == 'metadata' and value is not None:
                    provider.metadata_json = json_mod.dumps(value)
                elif key == 'metadata' and value is None:
                    provider.metadata_json = None
                else:
                    setattr(provider, key, value)
            await self.repository.update(provider_id, **update_data)
        return ProviderResponse.model_validate(provider)


class ModelService:
    def __init__(self, session: AsyncSession):
        self.repository = ModelRepository(session)
        self.provider_repository = ProviderRepository(session)

    async def create(self, model_create: ModelCreate) -> ModelResponse:
        provider = await self.provider_repository.get_by_id(model_create.provider_id)
        if provider is None:
            raise ProviderNotFound()
        existing = await self.repository.get_by_canonical_id(model_create.canonical_id)
        if existing is not None:
            raise ModelAlreadyExists()
        model = Model(
            provider_id=model_create.provider_id,
            canonical_id=model_create.canonical_id,
            display_name=model_create.display_name,
            description=model_create.description,
            context_window=model_create.context_window,
            max_output_tokens=model_create.max_output_tokens,
            supports_streaming=model_create.supports_streaming,
            supports_tools=model_create.supports_tools,
            supports_vision=model_create.supports_vision,
            supports_reasoning=model_create.supports_reasoning,
        )
        if model_create.capabilities:
            model.capabilities_json = json_mod.dumps(model_create.capabilities)
        if model_create.input_modalities:
            model.input_modalities = json_mod.dumps(model_create.input_modalities)
        if model_create.output_modalities:
            model.output_modalities = json_mod.dumps(model_create.output_modalities)
        created = await self.repository.create(model)
        return ModelResponse.model_validate(created)

    async def get_by_id(self, model_id: UUID) -> ModelResponse | None:
        model = await self.repository.get_by_id(model_id)
        if model is None:
            return None
        return await self._enrich(model)

    async def get_by_canonical_id(self, canonical_id: str) -> ModelResponse | None:
        model = await self.repository.get_by_canonical_id(canonical_id)
        if model is None:
            return None
        return await self._enrich(model)

    async def _enrich(self, model: Model) -> ModelResponse | None:
        provider = await self.provider_repository.get_by_id(model.provider_id)
        provider_name = provider.name if provider else None
        response = ModelResponse.model_validate(model)
        return response.model_copy(update={'provider_name': provider_name})

    async def list(self, *, limit: int = 50) -> list[ModelResponse]:
        models = await self.repository.list(limit=limit)
        results = []
        for m in models:
            enriched = await self._enrich(m)
            if enriched is not None:
                results.append(enriched)
        return results

    async def list_by_provider(self, provider_id: UUID, *, limit: int = 50) -> List[ModelResponse]:
        models = await self.repository.list_by_provider(provider_id=provider_id, limit=limit)
        results = []
        for m in models:
            enriched = await self._enrich(m)
            if enriched is not None:
                results.append(enriched)
        return results

    async def update(self, model_id: UUID, model_update: ModelUpdate) -> ModelResponse | None:
        model = await self.repository.get_by_id(model_id)
        if model is None:
            return None
        update_data = model_update.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            if (
                key in ('capabilities', 'input_modalities', 'output_modalities')
                and value is not None
            ):
                update_data[key] = json_mod.dumps(value)
        await self.repository.update(model_id, **update_data)
        return await self.get_by_id(model_id)
