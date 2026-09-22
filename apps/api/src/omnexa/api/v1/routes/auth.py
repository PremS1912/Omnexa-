"""Auth routes."""

from typing import Any

from fastapi import APIRouter, Depends, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_auth_service
from omnexa.domains.auth.exceptions import InvalidCredentials
from omnexa.domains.auth.schemas import LoginRequest, RegistrationRequest
from omnexa.domains.auth.service import AuthService, OrganizationService, decode_access_token

router = APIRouter(tags=["Auth"])
http_bearer = HTTPBearer(auto_error=False)


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegistrationRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    user = await auth_service.create_user(
        email=body.email,
        password=body.password,
        first_name=body.first_name,
        last_name=body.last_name,
    )

    org_service = OrganizationService(session)
    org = await org_service.create_organization(
        name=f"{body.first_name or body.email.split('@')[0]}'s Org",
        slug=body.email.split("@")[0].lower().replace(".", "-"),
        owner_id=user.id,
    )

    token_pair = await auth_service.create_token_pair(user, org)
    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
        },
        "organization": {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
        },
        "tokens": token_pair,
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    token_pair = await auth_service.authenticate(body.email, body.password)
    if token_pair is None:
        raise InvalidCredentials()
    return token_pair


@router.post("/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Security(http_bearer),
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise InvalidCredentials()
    revoked = await auth_service.revoke_token(credentials.credentials)
    if not revoked:
        raise InvalidCredentials()
    return {"message": "Logged out"}


@router.get("/me")
async def get_me(
    request: Request,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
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

    org_service = OrganizationService(session)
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
    return {
        "id": str(user.id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "organizations": orgs,
    }
