"""P12 — Sandbox tests."""

import pytest
from httpx import AsyncClient


class TestSandboxSessionCreation:
    @pytest.mark.asyncio
    async def test_create_session(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "sb@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={"code": 'print("hello")'},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert data["status"] in ("creating", "running")

    @pytest.mark.asyncio
    async def test_create_session_empty(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "sb2@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201

    @pytest.mark.asyncio
    async def test_sandbox_auth_required(self, async_client: AsyncClient):
        response = await async_client.post("/api/v1/sandbox/sessions")
        assert response.status_code == 401


class TestSandboxExecution:
    @pytest.mark.asyncio
    async def test_execute_code(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "ex@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/execute",
            json={"code": 'print("hello world")'},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] in ("completed", "running")

    @pytest.mark.asyncio
    async def test_execute_timeout(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "to@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/execute",
            json={"code": "import time\ntime.sleep(300)", "timeout": 1},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200 or response.status_code == 500

    @pytest.mark.asyncio
    async def test_session_status(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "pol@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={"code": 'print("test")'},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.get(
            f"/api/v1/sandbox/sessions/{session_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["id"] == session_id

    @pytest.mark.asyncio
    async def test_session_cancel(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "can@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={"code": 'print("cancel me")'},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/cancel",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_session_destroy(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "dest@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={"code": 'print("destroy me")'},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.delete(
            f"/api/v1/sandbox/sessions/{session_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200


class TestSandboxTenantIsolation:
    @pytest.mark.asyncio
    async def test_sandbox_scoped_to_org(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoSBA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "isoSBB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        create_a = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={"code": 'print("a")'},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        session_id = create_a.json()["id"]
        response = await async_client.get(
            f"/api/v1/sandbox/sessions/{session_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404


class TestCodeRunPython:
    @pytest.mark.asyncio
    async def test_code_run_python_via_sandbox(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "python@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        response = await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/execute",
            json={"code": "print(1 + 1)"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200


class TestSandboxLimits:
    @pytest.mark.asyncio
    async def test_output_limit(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "lim@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/sandbox/sessions",
            json={},
            headers={"Authorization": f"Bearer {token}"},
        )
        session_id = create.json()["id"]
        long_code = 'print("x" * 1000000)'
        response = await async_client.post(
            f"/api/v1/sandbox/sessions/{session_id}/execute",
            json={"code": long_code},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
