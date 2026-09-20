"""Admin domain dependencies."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.session import get_session
from omnexa.domains.admin.service import AdminService
from omnexa.domains.auth.deps import get_current_membership, get_current_user
from omnexa.domains.auth.exceptions import InsufficientPermission
from omnexa.domains.auth.models import User


def get_admin_service(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AdminService:
    return AdminService(session)


async def get_organization_id(
    request: Request,
    x_organization_id: Annotated[UUID | None, Header(alias='X-Organization-Id')] = None,
) -> UUID:
    """Extract and validate organization ID from state or header."""
    org_id = getattr(request.state, 'organization_id', None)
    if org_id is not None:
        if isinstance(org_id, str):
            return UUID(org_id)
        return org_id if isinstance(org_id, UUID) else UUID(str(org_id))
    if x_organization_id is not None:
        return x_organization_id
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail='Organization ID is required',
    )


async def require_admin_role(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    membership: Annotated[dict[str, Any], Depends(get_current_membership)],
) -> dict[str, Any]:
    """Require owner or admin role within the current organization context."""
    role = membership.get('role')
    if role not in ('owner', 'admin'):
        raise InsufficientPermission()
    return membership
