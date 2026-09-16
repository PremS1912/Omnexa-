"""Model domain dependencies."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.models.service import ModelService, ProviderService


def get_provider_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProviderService:
    return ProviderService(session)


def get_model_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ModelService:
    return ModelService(session)
