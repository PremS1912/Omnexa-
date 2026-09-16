"""Provider and model repositories."""

from __future__ import annotations

from typing import Any, List
from uuid import UUID

from sqlalchemy import Select, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.models.models import Model, Provider


class ProviderRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, provider: Provider) -> Provider:
        self.session.add(provider)
        await self.session.flush()
        return provider

    async def get_by_id(self, provider_id: UUID) -> Provider | None:
        result = await self.session.execute(select(Provider).where(Provider.id == provider_id))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Provider | None:
        result = await self.session.execute(select(Provider).where(Provider.name == name))
        return result.scalar_one_or_none()

    async def list(self, *, limit: int = 50) -> list[Provider]:
        query: Select[tuple[Provider]] = select(Provider).order_by(desc(Provider.created_at))
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update(self, provider_id: UUID, **kwargs: Any) -> Provider | None:
        provider = await self.get_by_id(provider_id)
        if provider is None:
            return None
        for key, value in kwargs.items():
            setattr(provider, key, value)
        await self.session.flush()
        return provider


class ModelRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, model: Model) -> Model:
        self.session.add(model)
        await self.session.flush()
        return model

    async def get_by_id(self, model_id: UUID) -> Model | None:
        result = await self.session.execute(select(Model).where(Model.id == model_id))
        return result.scalar_one_or_none()

    async def get_by_canonical_id(self, canonical_id: str) -> Model | None:
        result = await self.session.execute(select(Model).where(Model.canonical_id == canonical_id))
        return result.scalar_one_or_none()

    async def list(self, *, limit: int = 50) -> list[Model]:
        query: Select[tuple[Model]] = select(Model).order_by(desc(Model.created_at))
        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def list_by_provider(self, provider_id: UUID, *, limit: int = 50) -> List[Model]:
        query: Select[tuple[Model]] = select(Model).where(Model.provider_id == provider_id)
        query = query.order_by(desc(Model.created_at)).limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update(self, model_id: UUID, **kwargs: Any) -> Model | None:
        model = await self.get_by_id(model_id)
        if model is None:
            return None
        for key, value in kwargs.items():
            setattr(model, key, value)
        await self.session.flush()
        return model
