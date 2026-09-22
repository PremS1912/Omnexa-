"""Auth endpoint tests."""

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
        assert data["tokens"]["refresh_token"]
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
        assert "refresh_token" in data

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
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "logout@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["refresh_token"]
        response = await async_client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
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
