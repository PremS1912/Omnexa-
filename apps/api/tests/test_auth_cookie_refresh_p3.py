"""P3/P29 — httpOnly refresh cookie, refresh rotation, DB lockout.

Before this there was no /auth/refresh route at all, refresh tokens
never expired in the service check, reuse did not revoke the family
(the family id changed every rotation), and login lockout was
per-process in-memory.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.auth.models import LoginLockout, RefreshToken
from omnexa.domains.auth.service import AuthService, hash_token


def _refresh_from_cookie(response) -> str:  # type: ignore[no-untyped-def]
    """Refresh token now travels only in the httpOnly cookie."""
    assert response.json().get("refresh_token") is None or (
        response.json().get("tokens", {}).get("refresh_token") is None
    )
    cookie = response.headers.get("set-cookie", "")
    assert "omnexa_refresh_token=" in cookie
    return cookie.split("omnexa_refresh_token=", 1)[1].split(";", 1)[0]


def _email(label: str) -> str:
    return f"{label}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.mark.asyncio
async def test_login_sets_httponly_refresh_cookie_and_refresh_rotates(
    async_client: AsyncClient,
) -> None:
    email = _email("cookie")
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code == 201, reg.text
    set_cookie = reg.headers["set-cookie"]
    assert "omnexa_refresh_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    assert "SameSite=lax" in set_cookie

    first_refresh = _refresh_from_cookie(reg)
    # Cookie-only refresh (no body): client jar carries the cookie.
    refreshed = await async_client.post("/api/v1/auth/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    second_refresh = _refresh_from_cookie(refreshed)
    assert second_refresh != first_refresh
    assert "omnexa_refresh_token=" in refreshed.headers["set-cookie"]

    # Body refresh still works for existing clients.
    refreshed2 = await async_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": second_refresh}
    )
    assert refreshed2.status_code == 200, refreshed2.text


@pytest.mark.asyncio
async def test_refresh_reuse_revokes_family(async_client: AsyncClient) -> None:
    email = _email("reuse")
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    first_refresh = _refresh_from_cookie(reg)
    refreshed = await async_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": first_refresh}
    )
    assert refreshed.status_code == 200
    current_refresh = _refresh_from_cookie(refreshed)

    # Replaying the rotated token is a theft signal...
    replay = await async_client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert replay.status_code == 401
    # ...and the family's current token is revoked too.
    after = await async_client.post("/api/v1/auth/refresh", json={"refresh_token": current_refresh})
    assert after.status_code == 401


@pytest.mark.asyncio
async def test_expired_refresh_token_rejected(
    async_client: AsyncClient, session: AsyncSession
) -> None:
    email = _email("expired")
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    refresh = _refresh_from_cookie(reg)
    record = (
        await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh))
        )
    ).scalar_one()
    record.expires_at = datetime.now(UTC) - timedelta(days=1)
    await session.commit()

    response = await async_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_via_cookie_clears_it(async_client: AsyncClient) -> None:
    email = _email("logout-cookie")
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code == 201
    response = await async_client.post("/api/v1/auth/logout")
    assert response.status_code == 200, response.text
    assert "omnexa_refresh_token=" in response.headers["set-cookie"]
    # Cookie token revoked: refresh now fails.
    refreshed = await async_client.post("/api/v1/auth/refresh", json={})
    assert refreshed.status_code == 401


@pytest.mark.asyncio
async def test_db_lockout_persists_and_blocks_correct_password(
    async_client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "auth_rate_limit_login_max", 3)
    monkeypatch.setattr(settings, "auth_rate_limit_login_window_seconds", 900)
    monkeypatch.setattr(settings, "auth_rate_limit_lockout_seconds", 900)
    email = _email("dblLockout".lower())
    reg = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code == 201

    for _ in range(3):
        bad = await async_client.post(
            "/api/v1/auth/login", json={"email": email, "password": "wrong-password"}
        )
        assert bad.status_code == 401

    # Persisted in the DB (shared across replicas), keyed by hash only.
    rows = (await session.execute(select(LoginLockout))).scalars().all()
    mine = [r for r in rows if r.locked_until is not None]
    assert mine, "expected a locked login_lockouts row"
    assert all(email not in r.key_hash for r in rows)

    blocked = await async_client.post(
        "/api/v1/auth/login", json={"email": email, "password": "password123"}
    )
    assert blocked.status_code == 401

    # A fresh AuthService (another replica) sees the same lock.
    service = AuthService(session)
    assert await service.authenticate(email, "password123", "127.0.0.1") is None
