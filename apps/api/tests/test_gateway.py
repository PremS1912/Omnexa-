"""Tests for AI Gateway."""

import pytest
from httpx import AsyncClient


class TestGatewayChat:
    """Tests for gateway chat endpoint."""

    @pytest.mark.asyncio
    async def test_chat_test_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gw@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "test",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["content"]
        assert data["model"] == "test-model"

    @pytest.mark.asyncio
    async def test_chat_missing_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwmissing@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "nonexistent",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404


class TestGatewayStreaming:
    """Tests for SSE streaming."""

    @pytest.mark.asyncio
    async def test_stream_test_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "stream@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/gateway/chat/test/stream",
            json={
                "provider": "test",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")


class TestGatewayRetry:
    """Tests for gateway retry logic."""

    @pytest.mark.asyncio
    async def test_chat_returns_response(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "retry@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "test",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Retry test"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["content"]
