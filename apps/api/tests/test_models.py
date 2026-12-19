"""Tests for model management (M5)."""

import pytest
from httpx import AsyncClient


@pytest.fixture(autouse=True)
def _platform_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provider/model registry writes are platform-admin only (H3);
    these tests exercise the registry as the platform operator."""
    from omnexa.core.config import Settings

    monkeypatch.setattr(Settings, "is_platform_admin", lambda self, email: True)


class TestProviders:
    """Tests for provider CRUD."""

    @pytest.mark.asyncio
    async def test_create_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "prov@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/providers",
            json={
                "name": "openai",
                "display_name": "OpenAI",
                "description": "OpenAI provider",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "openai"
        assert data["display_name"] == "OpenAI"
        assert data["is_active"] is True
        assert data["id"]

    @pytest.mark.asyncio
    async def test_get_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "getprov@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/providers",
            json={"name": "anthropic", "display_name": "Anthropic"},
            headers={"Authorization": f"Bearer {token}"},
        )
        provider_id = create.json()["id"]
        response = await async_client.get(
            f"/api/v1/providers/{provider_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["name"] == "anthropic"

    @pytest.mark.asyncio
    async def test_list_providers(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "listprov@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/providers",
            json={"name": "google", "display_name": "Google"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/providers",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1

    @pytest.mark.asyncio
    async def test_duplicate_provider(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "dupprov@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/providers",
            json={"name": "test-provider", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/providers",
            json={"name": "test-provider", "display_name": "Test Duplicate"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_provider_auth_required(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/providers",
            json={"name": "unauth", "display_name": "Unauth"},
        )
        assert response.status_code == 401


class TestModels:
    """Tests for model CRUD."""

    @pytest.mark.asyncio
    async def test_register_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "model@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "openai", "display_name": "OpenAI"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "openai/test-model",
                "display_name": "Test Model",
                "supports_streaming": True,
                "supports_tools": True,
                "supports_vision": False,
                "supports_reasoning": False,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["canonical_id"] == "openai/test-model"
        assert data["supports_streaming"] is True
        assert data["is_active"] is True

    @pytest.mark.asyncio
    async def test_get_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "getmodel@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "anthropic", "display_name": "Anthropic"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        model = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "anthropic/test",
                "display_name": "Test Model",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        model_id = model.json()["id"]
        response = await async_client.get(
            f"/api/v1/models/{model_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["canonical_id"] == "anthropic/test"

    @pytest.mark.asyncio
    async def test_list_models(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "listmodel@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test-list", "display_name": "Test List"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/list1",
                "display_name": "Model 1",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/models",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1

    @pytest.mark.asyncio
    async def test_duplicate_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "dupmodel@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "openai", "display_name": "OpenAI"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "openai/dup",
                "display_name": "Original",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "openai/dup",
                "display_name": "Duplicate",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_resolve_model_by_canonical_id(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "resolve@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "openai", "display_name": "OpenAI"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "openai/resolvable",
                "display_name": "Resolvable",
                "supports_streaming": True,
                "supports_tools": True,
                "supports_vision": True,
                "supports_reasoning": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/models/canonical/openai/resolvable",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["canonical_id"] == "openai/resolvable"
        assert data["supports_streaming"] is True
        assert data["supports_tools"] is True
        assert data["supports_vision"] is True
        assert data["supports_reasoning"] is True

    @pytest.mark.asyncio
    async def test_resolve_unknown_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "unk@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.get(
            "/api/v1/models/canonical/unknown/model",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_model_provider_relationship(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "rel@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        model = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/model-rel",
                "display_name": "Model Rel",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert model.json()["provider_id"] == prov_id


class TestGatewayModelResolution:
    """Tests for gateway model resolution."""

    @pytest.mark.asyncio
    async def test_gateway_resolves_registered_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwresolve@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/registered",
                "display_name": "Registered",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "test",
                "model": "test/registered",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_gateway_rejects_unknown_model(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwunk@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "test",
                "model": "unknown/not-registered",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_gateway_cloud_without_config_fails_closed(self, async_client: AsyncClient):
        """No fake cloud adapter: unconfigured cloud must not return 200."""
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwadapter@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "cloud", "display_name": "Cloud"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "cloud/model",
                "display_name": "Cloud Model",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/gateway/chat",
            json={
                "provider": "cloud",
                "model": "cloud/model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_gateway_streaming_still_works(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gwstream@example.com", "password": "password123"},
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


class TestCapabilities:
    """Tests for model capabilities."""

    @pytest.mark.asyncio
    async def test_streaming_capability(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "capstream@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/streaming",
                "display_name": "Streaming Model",
                "supports_streaming": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        data = response.json()
        assert data["supports_streaming"] is True

    @pytest.mark.asyncio
    async def test_tools_capability(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "captools@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/tools",
                "display_name": "Tools Model",
                "supports_tools": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        data = response.json()
        assert data["supports_tools"] is True

    @pytest.mark.asyncio
    async def test_vision_capability(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "capvision@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/vision",
                "display_name": "Vision Model",
                "supports_vision": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        data = response.json()
        assert data["supports_vision"] is True

    @pytest.mark.asyncio
    async def test_reasoning_capability(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "capreason@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        prov = await async_client.post(
            "/api/v1/providers",
            json={"name": "test", "display_name": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        prov_id = prov.json()["id"]
        response = await async_client.post(
            "/api/v1/models",
            json={
                "provider_id": prov_id,
                "canonical_id": "test/reasoning",
                "display_name": "Reasoning Model",
                "supports_reasoning": True,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        data = response.json()
        assert data["supports_reasoning"] is True
