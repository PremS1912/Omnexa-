"""Auth domain dependencies."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.auth.exceptions import (
    InsufficientPermission,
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


async def resolve_member_organization(
    request: Request,
    user: User,
    session: AsyncSession,
) -> tuple[UUID, str]:
    """Resolve the requested organization and verify the user belongs to it.

    The organization may be selected with the ``X-Organization-ID`` header
    (multi-organization users) or defaults to the organization in the access
    token. Either way the authenticated user must hold a membership in it;
    a client-supplied header alone never grants access to another tenant.
    Non-members get 403 (``InsufficientPermission``).
    """
    requested = request.headers.get("X-Organization-ID") or getattr(
        request.state, "organization_id", None
    )
    if requested is None or requested == "":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context is required",
        )
    try:
        organization_id = requested if isinstance(requested, UUID) else UUID(str(requested))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid organization ID format",
        ) from exc

    membership = await session.execute(
        select(OrganizationMembership.role).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    role = membership.scalars().first()
    if role is None:
        raise InsufficientPermission()
    request.state.resolved_organization_id = organization_id
    request.state.membership_role = role
    return organization_id, role


async def resolve_member_organization_id(
    request: Request,
    user: User,
    session: AsyncSession,
) -> UUID:
    organization_id, _role = await resolve_member_organization(request, user, session)
    return organization_id


async def get_member_organization_id(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UUID:
    """Central tenant dependency: token/header org, DB membership verified.

    Usable as ``Depends(get_member_organization_id)`` or called directly
    with ``(request, user, session)`` from routes that already hold them.
    Every domain's ``get_organization_id`` aliases this function so no
    domain trusts the token's org claim without a membership re-check.
    """
    return await resolve_member_organization_id(request, user, session)


async def get_member_role(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> str:
    """Membership-verified role of the caller in the resolved organization."""
    _organization_id, role = await resolve_member_organization(request, user, session)
    return role


def require_org_role(*roles: str):  # type: ignore[no-untyped-def]
    """Dependency factory: caller must hold one of ``roles`` in the org."""

    async def _require(
        request: Request,
        user: Annotated[User, Depends(get_current_user)],
        session: Annotated[AsyncSession, Depends(get_session)],
    ) -> str:
        _organization_id, role = await resolve_member_organization(request, user, session)
        if role not in roles:
            raise InsufficientPermission()
        return role

    return _require


async def require_platform_admin(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Platform-admin gate for global (non-tenant) registries/settings.

    Fail-closed: email must be on ``PLATFORM_ADMIN_EMAILS`` (empty by
    default) AND the caller must hold owner/admin in the resolved org.
    """
    if not settings.is_platform_admin(user.email):
        raise InsufficientPermission()
    _organization_id, role = await resolve_member_organization(request, user, session)
    if role not in ("owner", "admin"):
        raise InsufficientPermission()
    return user


async def get_current_membership(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    user_id = getattr(request.state, "user_id", None)
    org_id = getattr(request.state, "resolved_organization_id", None) or getattr(
        request.state, "organization_id", None
    )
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
