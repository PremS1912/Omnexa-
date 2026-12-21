"""Password reset flow tests (forgot/reset, enumeration, expiry, reuse)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

import omnexa.api.v1.routes.auth as auth_routes
from omnexa.domains.auth.models import PasswordResetToken, RefreshToken, User


@pytest.fixture
def sent_emails(monkeypatch):
    sent: list[tuple[str, str]] = []

    async def fake_send(to_email: str, raw_token: str) -> bool:
        sent.append((to_email, raw_token))
        return True

    monkeypatch.setattr(auth_routes, "send_password_reset_email", fake_send)
    return sent


_RUN = uuid.uuid4().hex[:8]


def _email(name: str) -> str:
    # Unique per run: forgot-password commits, so rows survive reruns
    # against the shared test database.
    return f"{name}-{_RUN}@example.com"


async def _register(client: AsyncClient, email: str) -> None:
    resp = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert resp.status_code == 201, resp.text


class TestForgotPassword:
    @pytest.mark.asyncio
    async def test_generic_response_and_email_sent(self, async_client: AsyncClient, sent_emails):
        await _register(async_client, _email("reset1"))
        resp = await async_client.post(
            "/api/v1/auth/forgot-password", json={"email": _email("reset1")}
        )
        assert resp.status_code == 200
        assert "If an account exists" in resp.json()["message"]
        assert len(sent_emails) == 1
        assert sent_emails[0][0] == _email("reset1")
        assert len(sent_emails[0][1]) >= 32

    @pytest.mark.asyncio
    async def test_unknown_email_same_response_no_email(
        self, async_client: AsyncClient, sent_emails
    ):
        await _register(async_client, _email("reset2"))
        known = await async_client.post(
            "/api/v1/auth/forgot-password", json={"email": _email("reset2")}
        )
        unknown = await async_client.post(
            "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
        )
        # No user enumeration: identical status and body.
        assert unknown.status_code == known.status_code == 200
        assert unknown.json() == known.json()
        assert [e for e, _ in sent_emails] == [_email("reset2")]

    @pytest.mark.asyncio
    async def test_rate_limited_per_user(self, async_client: AsyncClient, sent_emails):
        await _register(async_client, _email("reset3"))
        for _ in range(5):
            resp = await async_client.post(
                "/api/v1/auth/forgot-password", json={"email": _email("reset3")}
            )
            assert resp.status_code == 200  # still generic
        # Default PASSWORD_RESET_MAX_PER_HOUR=3.
        assert len(sent_emails) == 3

    @pytest.mark.asyncio
    async def test_new_token_invalidates_previous(self, async_client: AsyncClient, sent_emails):
        await _register(async_client, _email("reset4"))
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset4")})
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset4")})
        first_token = sent_emails[0][1]
        resp = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": first_token, "new_password": "newpassword123"},
        )
        assert resp.status_code == 400


class TestResetPassword:
    @pytest.mark.asyncio
    async def test_reset_success_login_and_session_revoked(
        self, async_client: AsyncClient, sent_emails, session
    ):
        await _register(async_client, _email("reset5"))
        login = await async_client.post(
            "/api/v1/auth/login",
            json={"email": _email("reset5"), "password": "password123"},
        )
        assert login.status_code == 200
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset5")})
        token = sent_emails[0][1]
        resp = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "brandnewpass1"},
        )
        assert resp.status_code == 200, resp.text
        # Old password rejected, new password works.
        old = await async_client.post(
            "/api/v1/auth/login",
            json={"email": _email("reset5"), "password": "password123"},
        )
        assert old.status_code == 401
        new = await async_client.post(
            "/api/v1/auth/login",
            json={"email": _email("reset5"), "password": "brandnewpass1"},
        )
        assert new.status_code == 200
        # All pre-reset refresh sessions revoked.
        user = await session.scalar(select(User).where(User.email == _email("reset5")))
        tokens = (
            await session.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id))
        ).all()
        # The newest token is from the post-reset login; earlier ones revoked.
        assert sum(1 for t in tokens if not t.is_revoked) == 1

    @pytest.mark.asyncio
    async def test_token_single_use(self, async_client: AsyncClient, sent_emails):
        await _register(async_client, _email("reset6"))
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset6")})
        token = sent_emails[0][1]
        first = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "brandnewpass1"},
        )
        assert first.status_code == 200
        second = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "anotherpass123"},
        )
        assert second.status_code == 400
        assert second.json()["code"] == "auth.password_reset_token_invalid"

    @pytest.mark.asyncio
    async def test_expired_and_unknown_token_same_error(
        self, async_client: AsyncClient, sent_emails, session
    ):
        await _register(async_client, _email("reset7"))
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset7")})
        token = sent_emails[0][1]
        await session.execute(
            update(PasswordResetToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
        expired = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "brandnewpass1"},
        )
        unknown = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": "x" * 43, "new_password": "brandnewpass1"},
        )
        assert expired.status_code == unknown.status_code == 400
        assert expired.json() == unknown.json()

    @pytest.mark.asyncio
    async def test_short_new_password_rejected(self, async_client: AsyncClient, sent_emails):
        await _register(async_client, _email("reset8"))
        await async_client.post("/api/v1/auth/forgot-password", json={"email": _email("reset8")})
        resp = await async_client.post(
            "/api/v1/auth/reset-password",
            json={"token": sent_emails[0][1], "new_password": "short"},
        )
        assert resp.status_code == 422
