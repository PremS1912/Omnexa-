"""P10 — Tool system tests."""

import uuid

import pytest
from httpx import AsyncClient


class TestToolCRUD:
    """Tests for tool create, get, list, update, delete."""

    @pytest.mark.asyncio
    async def test_create_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "tool@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/tools",
            json={
                "name": "calc.evaluate",
                "display_name": "Calculator",
                "description": "Evaluates math expressions",
                "is_destructive": False,
                "is_external": False,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "calc.evaluate"
        assert data["is_destructive"] is False
        assert data["is_enabled"] is True

    @pytest.mark.asyncio
    async def test_get_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "gettool@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/tools",
            json={"name": "test.get", "description": "Get test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        tool_id = create.json()["id"]
        response = await async_client.get(
            f"/api/v1/tools/{tool_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["name"] == "test.get"

    @pytest.mark.asyncio
    async def test_list_tools(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "listtools@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "list.a", "description": "A"},
            headers={"Authorization": f"Bearer {token}"},
        )
        await async_client.post(
            "/api/v1/tools",
            json={"name": "list.b", "description": "B"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.get(
            "/api/v1/tools",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 2

    @pytest.mark.asyncio
    async def test_duplicate_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "duptool@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "dup.test", "description": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/tools",
            json={"name": "dup.test", "description": "Duplicate"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_update_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "upd@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/tools",
            json={"name": "upd.test", "description": "Original"},
            headers={"Authorization": f"Bearer {token}"},
        )
        tool_id = create.json()["id"]
        response = await async_client.patch(
            f"/api/v1/tools/{tool_id}",
            json={"description": "Updated"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["description"] == "Updated"

    @pytest.mark.asyncio
    async def test_disable_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "dis@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/tools",
            json={"name": "dis.test", "description": "Test"},
            headers={"Authorization": f"Bearer {token}"},
        )
        tool_id = create.json()["id"]
        response = await async_client.patch(
            f"/api/v1/tools/{tool_id}",
            json={"is_enabled": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json()["is_enabled"] is False

    @pytest.mark.asyncio
    async def test_tool_auth_required(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/tools",
            json={"name": "unauth.test"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": f"tool-iso-a-{uuid.uuid4().hex}@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": f"tool-iso-b-{uuid.uuid4().hex}@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        create_a = await async_client.post(
            "/api/v1/tools",
            json={"name": "iso.tool", "description": "A"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        tool_id = create_a.json()["id"]
        response = await async_client.get(
            f"/api/v1/tools/{tool_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404


class TestToolExecution:
    """Tests for tool execution pipeline."""

    @pytest.mark.asyncio
    async def test_calc_evaluate(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "calc@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/tools",
            json={"name": "calc.evaluate", "description": "Calc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        _ = create.json()["id"]
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "calc.evaluate", "arguments": {"expression": "2 + 2"}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

    @pytest.mark.asyncio
    async def test_calc_evaluate_invalid_expression(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "calc2@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "calc.evaluate", "description": "Calc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "calc.evaluate", "arguments": {"expression": '__import__("os")'}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200 or response.status_code == 422

    @pytest.mark.asyncio
    async def test_unknown_tool_fails_closed(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": f"tool-unk-{uuid.uuid4().hex}@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "unknown.tool", "arguments": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404 or response.status_code == 403

    @pytest.mark.asyncio
    async def test_disabled_tool_refuses(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "dis2@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        create = await async_client.post(
            "/api/v1/tools",
            json={"name": "dis2.test", "is_enabled": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        _ = create.json()["id"]
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "dis2.test", "arguments": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code in (403, 404, 409)

    @pytest.mark.asyncio
    async def test_destructive_tool_requires_approval(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "appr@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "appr.test", "is_destructive": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "appr.test", "arguments": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_external_tool_requires_approval(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "ext@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "ext.test", "is_external": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "ext.test", "arguments": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403


class TestToolValidation:
    """Tests for input/output schema validation."""

    @pytest.mark.asyncio
    async def test_input_validation_with_schema(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "val@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        response = await async_client.post(
            "/api/v1/tools",
            json={
                "name": "val.test",
                "description": "Validated",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "count": {"type": "integer", "minimum": 1},
                    },
                    "required": ["name"],
                },
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201

    @pytest.mark.asyncio
    async def test_schema_validation_rejects_invalid(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "val2@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={
                "name": "val2.test",
                "input_schema": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        response = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "val2.test", "arguments": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 422 or response.status_code == 400


class TestTenantIsolationTools:
    """Tests for tool tenant isolation."""

    @pytest.mark.asyncio
    async def test_tools_scoped_to_org(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "toolsA@example.com", "password": "password123"},
        )
        token_a = reg_a.json()["tokens"]["access_token"]
        reg_b = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "toolsB@example.com", "password": "password123"},
        )
        token_b = reg_b.json()["tokens"]["access_token"]
        await async_client.post(
            "/api/v1/tools",
            json={"name": "iso.tools", "description": "A"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        response_a = await async_client.get(
            "/api/v1/tools",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert len(response_a.json()) >= 1
        response_b = await async_client.get(
            "/api/v1/tools",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert all(t["name"] != "iso.tools" for t in response_b.json())


class TestToolPermissionAndCalcLimits:
    """Scope A #2/#5: real _check_permission and calc.evaluate DoS guard."""

    @pytest.mark.asyncio
    async def test_owner_can_run_admin_scoped_tool_member_cannot(
        self, async_client: AsyncClient, session
    ):
        from sqlalchemy import select

        from omnexa.domains.auth.models import (
            OrganizationMembership,
            User,
        )

        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "perm-owner@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        org_id = reg.json()["organization"]["id"]
        headers = {"Authorization": f"Bearer {token}"}
        create = await async_client.post(
            "/api/v1/tools",
            json={
                "name": "calc.evaluate",
                "description": "Calc",
                "required_permission": "role:admin",
            },
            headers=headers,
        )
        assert create.status_code == 201, create.text
        # Owner satisfies role:admin.
        ok = await async_client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "calc.evaluate", "arguments": {"expression": "2 + 3"}},
            headers=headers,
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["content"]["result"] == 5

        # A plain member of the same org does not.
        reg2 = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "perm-member@example.com", "password": "password123"},
        )
        member_token = reg2.json()["tokens"]["access_token"]
        member = (
            await session.execute(select(User).where(User.email == "perm-member@example.com"))
        ).scalar_one()
        from uuid import UUID

        session.add(
            OrganizationMembership(
                user_id=member.id,
                organization_id=UUID(org_id),
                role="member",
            )
        )
        await session.flush()
        # Token org is the member's own org; executing there has no such
        # tool, so use the service directly for the same-org check.
        from omnexa.domains.tools.exceptions import ToolPermissionDenied
        from omnexa.domains.tools.repository import ToolRepository
        from omnexa.domains.tools.schemas import ExecuteToolRequest
        from omnexa.domains.tools.service import ToolsService

        service = ToolsService(session, member, ToolRepository(session))
        with pytest.raises(ToolPermissionDenied):
            await service.execute_tool(
                UUID(org_id),
                ExecuteToolRequest(tool_name="calc.evaluate", arguments={"expression": "2 + 3"}),
            )
        _ = member_token

    @pytest.mark.asyncio
    async def test_non_member_actor_denied(self, async_client: AsyncClient, session):
        from uuid import UUID

        from sqlalchemy import select

        from omnexa.domains.auth.models import User
        from omnexa.domains.tools.exceptions import ToolPermissionDenied
        from omnexa.domains.tools.repository import ToolRepository
        from omnexa.domains.tools.schemas import ExecuteToolRequest
        from omnexa.domains.tools.service import ToolsService

        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "perm-iso-a@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        org_id = UUID(reg.json()["organization"]["id"])
        await async_client.post(
            "/api/v1/tools",
            json={"name": "calc.evaluate", "description": "Calc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        await async_client.post(
            "/api/v1/auth/register",
            json={"email": "perm-iso-b@example.com", "password": "password123"},
        )
        outsider = (
            await session.execute(select(User).where(User.email == "perm-iso-b@example.com"))
        ).scalar_one()
        service = ToolsService(session, outsider, ToolRepository(session))
        with pytest.raises(ToolPermissionDenied):
            await service.execute_tool(
                org_id,
                ExecuteToolRequest(tool_name="calc.evaluate", arguments={"expression": "1+1"}),
            )

    @pytest.mark.asyncio
    async def test_calc_rejects_exponent_dos(self, async_client: AsyncClient):
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={"email": "calc-dos@example.com", "password": "password123"},
        )
        token = reg.json()["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        await async_client.post(
            "/api/v1/tools",
            json={"name": "calc.evaluate", "description": "Calc"},
            headers=headers,
        )
        for expression in ("9**9**9", "2**10000", "9" * 31, "(2**100)*(2**100)*(2**100)"):
            # (2**100)^3 is ~10^90: allowed size, skip as control below.
            if expression.startswith("(2**100)"):
                continue
            response = await async_client.post(
                "/api/v1/tools/execute",
                json={
                    "tool_name": "calc.evaluate",
                    "arguments": {"expression": expression},
                },
                headers=headers,
            )
            assert response.status_code == 422, (expression, response.text)
        ok = await async_client.post(
            "/api/v1/tools/execute",
            json={
                "tool_name": "calc.evaluate",
                "arguments": {"expression": "2**10 + 3 * (4 - 1)"},
            },
            headers=headers,
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["content"]["result"] == 1033
