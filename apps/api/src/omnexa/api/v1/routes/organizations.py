"""Organization routes."""

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import (
    get_auth_service,
    get_current_membership,
    get_current_user,
    get_organization_service,
)
from omnexa.domains.auth.exceptions import (
    InsufficientPermission,
    OrganizationSlugTaken,
)
from omnexa.domains.auth.models import User
from omnexa.domains.auth.service import AuthService, OrganizationService, decode_access_token

router = APIRouter(tags=["Organizations"])


class OrganizationCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    slug: str


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_organization(
    body: OrganizationCreateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    org_service: OrganizationService = Depends(get_organization_service),
    auth_service: AuthService = Depends(get_auth_service),
    user: User = Depends(get_current_user),
    membership: dict[str, object] = Depends(get_current_membership),
) -> dict[str, Any]:
    if membership["role"] not in ("owner", "admin"):
        raise InsufficientPermission()

    try:
        org = await org_service.create_organization(
            name=body.name,
            slug=body.slug,
            owner_id=cast(UUID, membership["user_id"]),
        )
    except OrganizationSlugTaken:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists",
        ) from None

    return {
        "organization": {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
        }
    }


@router.get("/me")
async def get_my_organizations(
    request: Request,
    session: AsyncSession = Depends(get_session),
    org_service: OrganizationService = Depends(get_organization_service),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise InsufficientPermission()
    token = auth_header[7:]
    try:
        payload = decode_access_token(token)
    except Exception:
        raise InsufficientPermission() from None

    user = await auth_service.get_user_by_id(payload["sub"])
    if user is None:
        raise InsufficientPermission()

    memberships = await org_service.get_organizations_for_user(user.id)
    orgs = [
        {
            "id": str(m.organization.id),
            "name": m.organization.name,
            "slug": m.organization.slug,
            "role": m.role,
        }
        for m in memberships
    ]
    return {"organizations": orgs}
