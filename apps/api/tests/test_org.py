"""Organization endpoint tests."""

import pytest
from httpx import AsyncClient


class TestOrgCreate:
    """Tests for POST /organizations."""

    @pytest.mark.asyncio
    async def test_create_organization(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "org@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/organizations",
            json={"name": "Test Org", "slug": "test-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert "organization" in data
        assert data["organization"]["name"] == "Test Org"
        assert data["organization"]["slug"] == "test-org"

    @pytest.mark.asyncio
    async def test_create_organization_duplicate_slug(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "org2@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/organizations",
            json={"name": "Test Org", "slug": "dup-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/organizations",
            json={"name": "Another Org", "slug": "dup-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_create_organization_empty_name(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "org3@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/organizations",
            json={"name": "", "slug": "empty-name"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 422


class TestOrgList:
    """Tests for GET /organizations/me."""

    @pytest.mark.asyncio
    async def test_list_organizations(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "orglist@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.get(
            "/api/v1/organizations/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "organizations" in data
        assert isinstance(data["organizations"], list)
        assert len(data["organizations"]) >= 1
        org = data["organizations"][0]
        assert "id" in org
        assert "name" in org
        assert "slug" in org
        assert "role" in org
