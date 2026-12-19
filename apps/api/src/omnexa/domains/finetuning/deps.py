"""Fine-tuning domain dependencies (Phase 27)."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user, get_member_organization_id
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


# Central membership-verified tenant resolver (see auth.deps).
get_organization_id = get_member_organization_id
