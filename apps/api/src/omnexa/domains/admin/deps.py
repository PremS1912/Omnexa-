"""Admin domain dependencies."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings, get_settings
from omnexa.db.session import get_session
from omnexa.domains.admin.service import AdminService
from omnexa.domains.auth.deps import (
    get_current_membership,
    get_current_user,
    resolve_member_organization_id,
)
from omnexa.domains.auth.exceptions import InsufficientPermission
from omnexa.domains.auth.models import User


def get_admin_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AdminService:
    return AdminService(session)


async def get_organization_id(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UUID:
    """Organization for this request, verified against the user's memberships."""
    return await resolve_member_organization_id(request, user, session)


async def require_admin_role(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(get_current_membership)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Require platform-admin access to the global /admin endpoints.

    Two conditions, both mandatory (fail-closed):

    1. The user's email is on the explicit ``PLATFORM_ADMIN_EMAILS``
       allowlist (empty by default, so nobody qualifies). Owning or
       administering an organization never grants platform access by
       itself — every registrant owns their own organization.
    2. The user holds an owner/admin role in their current organization
       context.
    """
    if not settings.is_platform_admin(user.email):
        raise InsufficientPermission()
    role = membership.get("role")
    if role not in ("owner", "admin"):
        raise InsufficientPermission()
    return membership
