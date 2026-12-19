"""Auth endpoint tests."""

import uuid

import pytest
from httpx import AsyncClient


class TestAuthRegister:
    """Tests for POST /auth/register."""

    @pytest.mark.asyncio
    async def test_register_success(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "test@example.com",
                "password": "password123",
                "first_name": "Test",
                "last_name": "User",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert "user" in data
        assert "organization" in data
        assert "tokens" in data
        assert data["user"]["email"] == "test@example.com"
        assert data["organization"]["name"]
        assert data["tokens"]["access_token"]
        assert data["tokens"]["refresh_token"] is None  # cookie-only
        assert "omnexa_refresh_token=" in response.headers.get("set-cookie", "")
        assert data["tokens"]["token_type"] == "Bearer"

    @pytest.mark.asyncio
    async def test_register_duplicate_email(self, async_client: AsyncClient):
        await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "dup@example.com",
                "password": "password123",
            },
        )
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "dup@example.com",
                "password": "password123",
            },
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_register_invalid_email(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "not-an-email", "password": "password123"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_register_short_password(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "test2@example.com", "password": "short"},
        )
        assert response.status_code == 422


class TestAuthLogin:
    """Tests for POST /auth/login."""

    @pytest.mark.asyncio
    async def test_login_success(self, async_client: AsyncClient):
        await async_client.post(
            "/api/v1/auth/register",
            json={"email": "login@example.com", "password": "password123"},
        )
        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "login@example.com", "password": "password123"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["refresh_token"] is None  # cookie-only

    @pytest.mark.asyncio
    async def test_login_after_creating_second_owned_org(self, async_client: AsyncClient):
        """Regression: multi-org owners got login 500 MultipleResultsFound."""
        from omnexa.domains.auth.service import decode_access_token

        suffix = uuid.uuid4().hex[:10]
        email = f"multi-org-{suffix}@example.com"
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "password123"},
        )
        assert reg.status_code == 201
        personal_org_id = reg.json()["organization"]["id"]
        token = reg.json()["tokens"]["access_token"]

        created = await async_client.post(
            "/api/v1/organizations",
            json={"name": "Second Org", "slug": f"second-{suffix}"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert created.status_code == 201
        assert created.json()["organization"]["id"] != personal_org_id

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "password123"},
        )
        assert response.status_code == 200
        # Login lands in the personal (earliest owned) organization.
        payload = decode_access_token(response.json()["access_token"])
        assert payload["org"] == personal_org_id

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, async_client: AsyncClient):
        await async_client.post(
            "/api/v1/auth/register",
            json={"email": "login2@example.com", "password": "password123"},
        )
        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "login2@example.com", "password": "wrong"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_login_nonexistent_user(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "nope@example.com", "password": "password123"},
        )
        assert response.status_code == 401


class TestAuthLogout:
    """Tests for POST /auth/logout."""

    @pytest.mark.asyncio
    async def test_logout_valid_token(self, async_client: AsyncClient):
        await async_client.post(
            "/api/v1/auth/register",
            json={"email": "logout@example.com", "password": "password123"},
        )
        # Refresh token is cookie-only; logout revokes the cookie token.
        response = await async_client.post("/api/v1/auth/logout")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_logout_no_token(self, async_client: AsyncClient):
        response = await async_client.post("/api/v1/auth/logout")
        assert response.status_code == 401


class TestAuthMe:
    """Tests for GET /auth/me."""

    @pytest.mark.asyncio
    async def test_me_valid_token(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "me@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "me@example.com"

    @pytest.mark.asyncio
    async def test_me_no_token(self, async_client: AsyncClient):
        response = await async_client.get("/api/v1/auth/me")
        assert response.status_code == 401


class TestLoginLockout:
    """Scope A #5: AUTH_RATE_LIMIT_* lockout is wired, not just config."""

    @pytest.mark.asyncio
    async def test_lockout_after_max_failures_blocks_correct_password(
        self, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ):
        from omnexa.core.config import settings
        from omnexa.domains.auth.service import login_attempt_tracker

        login_attempt_tracker.reset()
        # DB-backed lockout commits: unique emails keep reruns green.
        suffix = uuid.uuid4().hex[:10]
        email = f"lockout-{suffix}@example.com"
        other_email = f"lockout-other-{suffix}@example.com"
        monkeypatch.setattr(settings, "auth_rate_limit_login_max", 3)
        monkeypatch.setattr(settings, "auth_rate_limit_login_window_seconds", 900)
        monkeypatch.setattr(settings, "auth_rate_limit_lockout_seconds", 900)
        try:
            reg = await async_client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "password123"},
            )
            assert reg.status_code == 201
            for _ in range(3):
                bad = await async_client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": "wrong-password"},
                )
                assert bad.status_code == 401
            # Locked: even the correct password is refused.
            locked = await async_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "password123"},
            )
            assert locked.status_code == 401
            # A different account from the same client is unaffected.
            other = await async_client.post(
                "/api/v1/auth/register",
                json={"email": other_email, "password": "password123"},
            )
            assert other.status_code == 201
            ok = await async_client.post(
                "/api/v1/auth/login",
                json={"email": other_email, "password": "password123"},
            )
            assert ok.status_code == 200
        finally:
            login_attempt_tracker.reset()

    def test_tracker_window_and_success_reset(self, monkeypatch: pytest.MonkeyPatch):
        from omnexa.core.config import settings
        from omnexa.domains.auth.service import LoginAttemptTracker

        monkeypatch.setattr(settings, "auth_rate_limit_login_max", 2)
        monkeypatch.setattr(settings, "auth_rate_limit_login_window_seconds", 900)
        monkeypatch.setattr(settings, "auth_rate_limit_lockout_seconds", 900)
        tracker = LoginAttemptTracker()
        assert tracker.record_failure("a@example.com", "1.2.3.4") is False
        tracker.record_success("a@example.com", "1.2.3.4")
        assert tracker.record_failure("a@example.com", "1.2.3.4") is False
        assert tracker.is_locked("a@example.com", "1.2.3.4") is False
        assert tracker.record_failure("a@example.com", "1.2.3.4") is True
        assert tracker.is_locked("a@example.com", "1.2.3.4") is True
        # Lock is scoped to the attacking IP.
        assert tracker.is_locked("a@example.com", "5.6.7.8") is False
