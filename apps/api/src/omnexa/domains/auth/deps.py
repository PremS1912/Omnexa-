"""Auth domain dependencies."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.auth.exceptions import (
    InvalidCredentials,
    OrganizationNotFound,
)
from omnexa.domains.auth.models import (
    OrganizationMembership,
    User,
)
from omnexa.domains.auth.service import AuthService, OrganizationService, decode_access_token

http_bearer = HTTPBearer(auto_error=False)


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthService:
    return AuthService(session)


def get_organization_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrganizationService:
    return OrganizationService(session)


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise InvalidCredentials()

    token = auth_header[7:]
    try:
        payload = decode_access_token(token)
    except Exception:
        raise InvalidCredentials() from None

    user = await auth_service.get_user_by_id(payload["sub"])
    if user is None or not user.is_active:
        raise InvalidCredentials()

    request.state.user_id = user.id
    request.state.organization_id = payload["org"]

    return user


async def get_current_membership(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    user_id = getattr(request.state, "user_id", None)
    org_id = getattr(request.state, "organization_id", None)
    if user_id is None or org_id is None:
        raise InvalidCredentials()

    membership = await session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == org_id,
        )
    )
    membership_record = membership.scalar_one_or_none()
    if membership_record is None:
        raise OrganizationNotFound()

    return {
        "user_id": user_id,
        "organization_id": org_id,
        "role": membership_record.role,
    }
