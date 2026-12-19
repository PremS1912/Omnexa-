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


class TestProductionFailClosed:
    """Fake adapters must not answer in production (Scope A #1)."""

    def _cfg(self, **overrides):
        from types import SimpleNamespace

        base = {
            "app_env": "production",
            "is_production": True,
            "ai_provider": "",
            "ai_base_url": "",
            "ai_api_key": "",
            "ai_model": "",
        }
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_production_without_provider_has_no_adapters(self):
        from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
        from omnexa.domains.ai_gateway.service import build_gateway_service

        service = build_gateway_service(self._cfg())
        assert service.provider_names == []
        assert service.default_provider is None
        with pytest.raises(ProviderNotConfigured):
            service.get_adapter("test")

    def test_production_rejects_test_provider(self):
        from omnexa.domains.ai_gateway.service import build_gateway_service

        service = build_gateway_service(self._cfg(ai_provider="test"))
        assert service.provider_names == []
        assert "not allowed in production" in (service.unavailable_reason or "")

    def test_production_cloud_requires_base_url_and_key(self):
        from omnexa.domains.ai_gateway.service import build_gateway_service

        missing = build_gateway_service(self._cfg(ai_provider="cloud"))
        assert missing.provider_names == []
        configured = build_gateway_service(
            self._cfg(
                ai_provider="cloud",
                ai_base_url="https://api.example.com/v1",
                ai_api_key="test-key-not-real",
                ai_model="example-model",
            )
        )
        assert configured.provider_names == ["cloud"]
        assert configured.default_provider == "cloud"
        assert configured.default_model == "example-model"

    def test_development_keeps_test_adapter_but_no_fake_cloud(self):
        from omnexa.domains.ai_gateway.service import build_gateway_service

        service = build_gateway_service(self._cfg(app_env="development", is_production=False))
        assert "test" in service.provider_names
        assert "cloud" not in service.provider_names
        assert service.default_provider == "test"

    @pytest.mark.asyncio
    async def test_production_chat_and_stream_return_503(
        self, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ):
        from omnexa.core.config import settings

        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwprod@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        monkeypatch.setattr(settings, "app_env", "production")
        monkeypatch.setattr(settings, "ai_provider", "")
        monkeypatch.setattr(settings, "ai_base_url", "")
        monkeypatch.setattr(settings, "ai_api_key", "")
        monkeypatch.setattr(settings, "ai_model", "")
        headers = {"Authorization": f"Bearer {token}"}
        chat = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "test",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers=headers,
        )
        assert chat.status_code == 503
        assert chat.json()["detail"]["code"] == "gateway.provider_not_configured"
        stream = await async_client.post(
            "/api/v1/gateway/chat/test/stream",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers=headers,
        )
        assert stream.status_code == 503
        conv_stream = await async_client.post(
            "/api/v1/conversations/chat/stream",
            json={
                "conversation_id": "00000000-0000-0000-0000-000000000001",
                "role": "user",
                "content": "Hello",
            },
            headers=headers,
        )
        assert conv_stream.status_code == 503

    @pytest.mark.asyncio
    async def test_content_generator_fails_closed_in_production(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        from omnexa.core.config import settings
        from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
        from omnexa.domains.ai_gateway.service import build_gateway_service
        from omnexa.domains.content.generator import ContentGenerator

        monkeypatch.setattr(settings, "app_env", "production")
        monkeypatch.setattr(settings, "ai_provider", "")
        generator = ContentGenerator(gateway_service=build_gateway_service())
        with pytest.raises(ProviderNotConfigured):
            await generator.generate_grounded_draft(
                brief_title="T",
                topic="topic",
                target_audience="readers",
                target_intent="informational",
                tone="professional",
                primary_keywords=["topic"],
                secondary_keywords=[],
                outline=[],
                key_takeaways=[],
                evidence_sources=[],
            )
