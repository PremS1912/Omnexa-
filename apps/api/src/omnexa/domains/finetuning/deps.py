"""Fine-tuning domain dependencies (Phase 27)."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.finetuning.repository import FineTuningRepository
from omnexa.domains.finetuning.service import FineTuningService


async def get_finetuning_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FineTuningService:
    return FineTuningService(
        session, FineTuningRepository(session), settings, actor_user_id=auth_user.id
    )


async def get_organization_id(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, "organization_id", None)
    if org_id is None:
        raise ValueError("No organization context")
    return uuid.UUID(str(org_id))
