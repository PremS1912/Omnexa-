"""Tests for conversation endpoints."""

import pytest
from httpx import AsyncClient


class TestProjects:
    """Tests for project CRUD."""

    @pytest.mark.asyncio
    async def test_create_project(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "proj@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/projects",
            json={"name": "Test Project"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Project"
        assert data["organization_id"]

    @pytest.mark.asyncio
    async def test_list_projects(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "projlist@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/projects",
            json={"name": "Project 1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/projects",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "has_more" in data

    @pytest.mark.asyncio
    async def test_get_project(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "projget@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/projects",
            json={"name": "My Project"},
            headers={"Authorization": f"Bearer {token}"},
        )
        project_id = create.json()["id"]
        response = await async_client.get(
            f"/api/v1/projects/{project_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["name"] == "My Project"


class TestConversations:
    """Tests for conversation CRUD."""

    @pytest.mark.asyncio
    async def test_create_conversation(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "conv@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        project = await async_client.post(
            "/api/v1/projects",
            json={"name": "Conv Project"},
            headers={"Authorization": f"Bearer {token}"},
        )
        project_id = project.json()["id"]
        response = await async_client.post(
            "/api/v1/conversations",
            json={"project_id": project_id, "title": "My Conversation"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "My Conversation"

    @pytest.mark.asyncio
    async def test_list_conversations(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "convlist@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/conversations",
            json={"title": "Conv 1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/conversations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "items" in data


class TestMessages:
    """Tests for message CRUD."""

    @pytest.mark.asyncio
    async def test_create_message(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "msg@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        conv = await async_client.post(
            "/api/v1/conversations",
            json={"title": "Msg Conv"},
            headers={"Authorization": f"Bearer {token}"},
        )
        conv_id = conv.json()["id"]
        response = await async_client.post(
            "/api/v1/messages",
            json={
                "conversation_id": conv_id,
                "role": "user",
                "content": "Hello",
                "model": "test-model",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["role"] == "user"
        assert data["content"] == "Hello"
        assert data["model"] == "test-model"

    @pytest.mark.asyncio
    async def test_invalid_message_role(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "badrole@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        conv = await async_client.post(
            "/api/v1/conversations",
            json={"title": "Bad Role Conv"},
            headers={"Authorization": f"Bearer {token}"},
        )
        conv_id = conv.json()["id"]
        response = await async_client.post(
            "/api/v1/messages",
            json={
                "conversation_id": conv_id,
                "role": "invalid_role",
                "content": "Hello",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_list_messages(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "msglist@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        conv = await async_client.post(
            "/api/v1/conversations",
            json={"title": "List Conv"},
            headers={"Authorization": f"Bearer {token}"},
        )
        conv_id = conv.json()["id"]
        await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id, "role": "user", "content": "Msg 1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/messages",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["items"]) >= 1

    @pytest.mark.asyncio
    async def test_list_messages_chronological(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "msgorder@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        conv = await async_client.post(
            "/api/v1/conversations",
            json={"title": "Order"},
            headers={"Authorization": f"Bearer {token}"},
        )
        conv_id = conv.json()["id"]
        for text in ("first", "second", "third"):
            await async_client.post(
                "/api/v1/messages",
                json={
                    "conversation_id": conv_id,
                    "role": "user",
                    "content": text,
                    "generate_reply": False,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
        response = await async_client.get(
            f"/api/v1/messages?conversation_id={conv_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        contents = [m["content"] for m in response.json()["items"]]
        assert contents == ["first", "second", "third"]

    @pytest.mark.asyncio
    async def test_message_tenant_isolation(self, async_client: AsyncClient):
        """Messages from org A should not be visible to org B."""
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]

        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]

        conv_a = await async_client.post(
            "/api/v1/conversations",
            json={"title": "Org A Conv"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        conv_id_a = conv_a.json()["id"]
        msg_a = await async_client.post(
            "/api/v1/messages",
            json={"conversation_id": conv_id_a, "role": "user", "content": "Secret"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        msg_id = msg_a.json()["id"]

        response = await async_client.get(
            f"/api/v1/messages/{msg_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404


class TestProjectTenantIsolation:
    """Scope A #5: GET /projects/{id} must not leak across tenants."""

    @pytest.mark.asyncio
    async def test_get_project_from_other_org_is_404(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "proj-iso-a@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/projects",
            json={"name": "Org A Secret Project"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        project_id = create.json()["id"]

        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "proj-iso-b@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        response = await async_client.get(
            f"/api/v1/projects/{project_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404
        assert "Org A Secret Project" not in response.text
