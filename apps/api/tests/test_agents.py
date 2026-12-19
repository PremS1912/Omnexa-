"""P13 — Agent engine tests."""

import pytest
from httpx import AsyncClient


class TestAgentDefinitionCRUD:
    @pytest.mark.asyncio
    async def test_create_agent(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "agent@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/agents",
            json={
                "name": "test-agent",
                "purpose": "Test agent",
                "system_instructions": "You are a test agent",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "test-agent"
        assert data["allowed_tools"] == []
        assert data["version"] == 1

    @pytest.mark.asyncio
    async def test_get_agent(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "geta@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/agents",
            json={"name": "get-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = create.json()["id"]
        response = await async_client.get(
            f"/api/v1/agents/{agent_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["name"] == "get-agent"

    @pytest.mark.asyncio
    async def test_list_agents(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "lista@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/agents",
            json={"name": "list-a"},
            headers={"Authorization": f"Bearer {token}"},
        )
        await async_client.post(
            "/api/v1/agents",
            json={"name": "list-b"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/agents",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert len(response.json()) >= 2

    @pytest.mark.asyncio
    async def test_update_agent(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "upda@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/agents",
            json={"name": "upd-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = create.json()["id"]
        response = await async_client.patch(
            f"/api/v1/agents/{agent_id}",
            json={"purpose": "Updated purpose"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["purpose"] == "Updated purpose"
        assert response.json()["version"] == 2

    @pytest.mark.asyncio
    async def test_agent_auth_required(self, async_client: AsyncClient):
        response = await async_client.post("/api/v1/agents", json={"name": "noauth"})
        assert response.status_code == 401


class TestAgentToolWhitelist:
    @pytest.mark.asyncio
    async def test_empty_whitelist_default(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "empty@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/agents",
            json={"name": "empty-whitelist"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.json()["allowed_tools"] == []

    @pytest.mark.asyncio
    async def test_whitelist_with_tools(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "wl@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "wl.tool", "description": "Tool"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/agents",
            json={"name": "wl-agent", "allowed_tools": ["wl.tool"]},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.json()["allowed_tools"] == ["wl.tool"]


class TestAgentBudgets:
    @pytest.mark.asyncio
    async def test_default_budgets(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "bud@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/agents",
            json={
                "name": "budget-agent",
                "max_steps": 5,
                "max_tokens": 8000,
                "max_tool_calls": 10,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.json()["max_steps"] == 5
        assert response.json()["max_tokens"] == 8000
        assert response.json()["max_tool_calls"] == 10


class TestAgentRun:
    @pytest.mark.asyncio
    async def test_create_run(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "run@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "run-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        response = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test goal"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 202
        data = response.json()
        # Created pending and actually started in the background; by the
        # time we read it back the test-provider loop has completed it.
        assert data["status"] == "pending"
        fetched = await async_client.get(
            f"/api/v1/agents/runs/{data['id']}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert fetched.json()["status"] == "completed"

    @pytest.mark.asyncio
    async def test_get_run(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "runget@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "runget-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        run = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        run_id = run.json()["id"]
        response = await async_client.get(
            f"/api/v1/agents/runs/{run_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_cancel_run(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "cancel@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "cancel-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        run = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        run_id = run.json()["id"]
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/cancel",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_resume_run(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "resume@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "resume-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        run = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test", "execute": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        run_id = run.json()["id"]
        assert run.json()["status"] == "pending"
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/resume",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_list_runs(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "listruns@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "listruns-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "A"},
            headers={"Authorization": f"Bearer {token}"},
        )
        await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "B"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/agents/runs",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, f"List runs: {response.status_code}: {response.text}"

    @pytest.mark.asyncio
    async def test_cannot_resume_cancelled_run(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "cancelres@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "cancelres-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        run = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        run_id = run.json()["id"]
        cancel = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/cancel",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert cancel.status_code == 200
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/resume",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_get_steps(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "steps@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        agent = await async_client.post(
            "/api/v1/agents",
            json={"name": "steps-agent"},
            headers={"Authorization": f"Bearer {token}"},
        )
        agent_id = agent.json()["id"]
        run = await async_client.post(
            f"/api/v1/agents/{agent_id}/runs",
            json={"goal": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        run_id = run.json()["id"]
        response = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/steps",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200


class TestAgentTenantIsolation:
    @pytest.mark.asyncio
    async def test_agent_scoped_to_org(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoAgA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoAgB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        create_a = await async_client.post(
            "/api/v1/agents",
            json={"name": "iso.agent"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        agent_id = create_a.json()["id"]
        response = await async_client.get(
            f"/api/v1/agents/{agent_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404
