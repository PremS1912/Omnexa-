"""Files domain dependencies (Phase 7)."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_current_user, resolve_member_organization_id
from omnexa.domains.auth.models import User
from omnexa.domains.files.repository import FilesRepository
from omnexa.domains.files.service import FilesService
from omnexa.domains.files.storage import FileStorage, build_storage


def get_file_storage(
    settings: Annotated[Settings, Depends(get_settings)],
) -> FileStorage:
    """Configured storage backend; misconfiguration fails closed (503)."""
    return build_storage(settings)


async def get_files_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FilesService:
    return FilesService(
        session,
        FilesRepository(session),
        storage,
        settings,
        actor_user_id=auth_user.id,
    )


async def get_organization_id(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_user: Annotated[User, Depends(get_current_user)],
) -> uuid.UUID:
    """Organization from the token, or a header the user is a member of."""
    return await resolve_member_organization_id(request, auth_user, session)
