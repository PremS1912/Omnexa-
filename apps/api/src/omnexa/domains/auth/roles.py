"""Organization role checks shared by approval/privileged-action paths.

Role matrix (fault review H4):
- ``member``: ordinary tenant work.
- ``admin`` / ``owner``: approve other members' gated actions, edit
  privileged tool fields (``required_permission`` / ``is_destructive``).
- Separation of duties: an approver must never be the requester.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.exceptions import InsufficientPermission
from omnexa.domains.auth.models import OrganizationMembership

ADMIN_ROLES = ("owner", "admin")


async def get_membership_role(
    session: AsyncSession, organization_id: UUID, user_id: UUID | None
) -> str | None:
    if user_id is None:
        return None
    result = await session.execute(
        select(OrganizationMembership.role).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    return result.scalars().first()


async def require_org_admin(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID | None,
    *,
    requester_id: UUID | None = None,
) -> str:
    """Require owner/admin role; with ``requester_id``, enforce SoD."""
    if requester_id is not None and user_id is not None and user_id == requester_id:
        raise InsufficientPermission()
    role = await get_membership_role(session, organization_id, user_id)
    if role not in ADMIN_ROLES:
        raise InsufficientPermission()
    return role
