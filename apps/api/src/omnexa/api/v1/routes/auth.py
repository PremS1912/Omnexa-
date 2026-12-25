"""Auth routes.

Token storage: register/login/refresh set the refresh token ONLY as
an httpOnly cookie scoped to ``/api/v1/auth``; response bodies carry
``refresh_token: null`` so JS-readable storage never holds the
long-lived credential (fault review H9/medium-auth). Clients keep the
short-lived access token in memory and call ``POST /auth/refresh``
with the cookie. A body ``refresh_token`` is still accepted on
refresh/logout for non-browser clients that obtained one out of band.
Reuse of a rotated token revokes the whole family.
"""

import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from omnexa.core.config import settings
from omnexa.core.mailer import send_password_reset_email
from omnexa.db.session import get_session
from omnexa.domains.auth.deps import get_auth_service
from omnexa.domains.auth.exceptions import InvalidCredentials, OrganizationSlugTaken
from omnexa.domains.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    RegistrationRequest,
    ResetPasswordRequest,
)
from omnexa.domains.auth.service import AuthService, OrganizationService, decode_access_token
from omnexa.observability.audit import audit_event

router = APIRouter(tags=["Auth"])
http_bearer = HTTPBearer(auto_error=False)

_COOKIE_PATH = "/api/v1/auth"


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


def _set_refresh_cookie(response: Response, token_pair: dict[str, Any]) -> None:
    secure = settings.auth_cookie_secure
    if secure is None:
        secure = settings.is_production
    samesite = settings.auth_cookie_samesite.strip().lower()
    if samesite not in ("lax", "strict", "none"):
        samesite = "lax"
    if samesite == "none":
        secure = True  # browsers reject SameSite=None without Secure
    response.set_cookie(
        key=settings.auth_refresh_cookie_name,
        value=str(token_pair["refresh_token"]),
        max_age=settings.auth_refresh_token_expiry_days * 24 * 60 * 60,
        path=_COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite=samesite,  # type: ignore[arg-type]
    )


def _body_token_pair(token_pair: dict[str, Any]) -> dict[str, Any]:
    """Token pair for the response body: refresh token is cookie-only."""
    return {**token_pair, "refresh_token": None}


def _clear_refresh_cookie(response: Response) -> None:
    # Attributes must match _set_refresh_cookie or browsers keep the
    # cookie (notably SameSite=None/Secure cross-site cookies).
    secure = settings.auth_cookie_secure
    if secure is None:
        secure = settings.is_production
    samesite = settings.auth_cookie_samesite.strip().lower()
    if samesite not in ("lax", "strict", "none"):
        samesite = "lax"
    response.delete_cookie(
        key=settings.auth_refresh_cookie_name,
        path=_COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite=samesite,  # type: ignore[arg-type]
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegistrationRequest,
    request: Request,
    response: Response,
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
    base_slug = re.sub(r"[^a-z0-9-]+", "-", body.email.split("@")[0].lower()).strip("-")
    base_slug = base_slug[:100] or "org"
    org = None
    for attempt in range(5):
        slug = base_slug if attempt == 0 else f"{base_slug}-{uuid.uuid4().hex[:8]}"
        try:
            org = await org_service.create_organization(
                name=f"{body.first_name or body.email.split('@')[0]}'s Org"[:255],
                slug=slug,
                owner_id=user.id,
            )
            break
        except OrganizationSlugTaken:
            continue
    if org is None:  # pragma: no cover - 5 collisions in a row
        raise OrganizationSlugTaken()

    token_pair = await auth_service.create_token_pair(user, org)
    await session.commit()
    audit_event("auth.register", outcome="success", actor_id=user.id, organization_id=org.id)
    _set_refresh_cookie(response, token_pair)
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
        "tokens": _body_token_pair(token_pair),
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    client_ip = request.client.host if request.client else None
    token_pair = await auth_service.authenticate(body.email, body.password, client_ip)
    if token_pair is None:
        raise InvalidCredentials()
    await session.commit()
    _set_refresh_cookie(response, token_pair)
    return _body_token_pair(token_pair)


@router.post("/refresh")
async def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    """Rotate the refresh token (cookie preferred, body accepted)."""
    token = (body.refresh_token if body else None) or request.cookies.get(
        settings.auth_refresh_cookie_name
    )
    if not token:
        raise InvalidCredentials()
    token_pair = await auth_service.refresh_token(token)
    if token_pair is None:
        raise InvalidCredentials()
    await session.commit()
    _set_refresh_cookie(response, token_pair)
    return _body_token_pair(token_pair)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Security(http_bearer),
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    # Existing clients send the refresh token as Bearer; cookie clients
    # send nothing and the cookie token is revoked instead.
    token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    token = token or request.cookies.get(settings.auth_refresh_cookie_name)
    if not token:
        raise InvalidCredentials()
    revoked = await auth_service.revoke_token(token)
    if not revoked:
        raise InvalidCredentials()
    audit_event("auth.logout", outcome="success")
    _clear_refresh_cookie(response)
    return {"message": "Logged out"}


_GENERIC_RESET_MESSAGE = "If an account exists for that email, a password reset link has been sent."


@router.post("/forgot-password")
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, Any]:
    """Request a reset email. Always the same generic response."""
    result = await auth_service.request_password_reset(body.email)
    if result is not None:
        user, raw_token = result
        # Commit the token before emailing so the link works even if
        # mail delivery is slow; token/password are never logged.
        await session.commit()
        await send_password_reset_email(user.email, raw_token)
    return {"message": _GENERIC_RESET_MESSAGE}


@router.post("/reset-password")
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> Any:
    """Consume a single-use reset token and set a new password."""
    ok = await auth_service.reset_password(body.token, body.new_password)
    if not ok:
        return JSONResponse(
            status_code=400,
            content={
                "type": "https://omnexa.invalid/problems/password-reset",
                "title": "Password reset failed",
                "status": 400,
                "code": "auth.password_reset_token_invalid",
                "detail": "This reset link is invalid or has expired. Request a new one.",
            },
        )
    _clear_refresh_cookie(response)
    return {"message": "Password updated. Sign in with your new password."}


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
