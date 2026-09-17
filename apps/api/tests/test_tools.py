"""P10 — Tool system tests."""

import pytest
from httpx import AsyncClient


class TestToolCRUD:
    """Tests for tool create, get, list, update, delete."""

    @pytest.mark.asyncio
    async def test_create_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'tool@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        response = await async_client.post(
            '/api/v1/tools',
            json={
                'name': 'calc.evaluate',
                'display_name': 'Calculator',
                'description': 'Evaluates math expressions',
                'is_destructive': False,
                'is_external': False,
            },
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 201
        data = response.json()
        assert data['name'] == 'calc.evaluate'
        assert data['is_destructive'] is False
        assert data['is_enabled'] is True

    @pytest.mark.asyncio
    async def test_get_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'gettool@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        create = await async_client.post(
            '/api/v1/tools',
            json={'name': 'test.get', 'description': 'Get test'},
            headers={'Authorization': f'Bearer {token}'},
        )
        tool_id = create.json()['id']
        response = await async_client.get(
            f'/api/v1/tools/{tool_id}',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        assert response.json()['name'] == 'test.get'

    @pytest.mark.asyncio
    async def test_list_tools(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'listtools@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'list.a', 'description': 'A'},
            headers={'Authorization': f'Bearer {token}'},
        )
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'list.b', 'description': 'B'},
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.get(
            '/api/v1/tools',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 2

    @pytest.mark.asyncio
    async def test_duplicate_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'duptool@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'dup.test', 'description': 'Test'},
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.post(
            '/api/v1/tools',
            json={'name': 'dup.test', 'description': 'Duplicate'},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_update_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'upd@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        create = await async_client.post(
            '/api/v1/tools',
            json={'name': 'upd.test', 'description': 'Original'},
            headers={'Authorization': f'Bearer {token}'},
        )
        tool_id = create.json()['id']
        response = await async_client.patch(
            f'/api/v1/tools/{tool_id}',
            json={'description': 'Updated'},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        assert response.json()['description'] == 'Updated'

    @pytest.mark.asyncio
    async def test_disable_tool(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'dis@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        create = await async_client.post(
            '/api/v1/tools',
            json={'name': 'dis.test', 'description': 'Test'},
            headers={'Authorization': f'Bearer {token}'},
        )
        tool_id = create.json()['id']
        response = await async_client.patch(
            f'/api/v1/tools/{tool_id}',
            json={'is_enabled': False},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        assert response.json()['is_enabled'] is False

    @pytest.mark.asyncio
    async def test_tool_auth_required(self, async_client: AsyncClient):
        response = await async_client.post(
            '/api/v1/tools',
            json={'name': 'unauth.test'},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'isoA@example.com', 'password': 'password123'},
        )
        token_a = reg_a.json()['tokens']['access_token']
        reg_b = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'isoB@example.com', 'password': 'password123'},
        )
        token_b = reg_b.json()['tokens']['access_token']
        create_a = await async_client.post(
            '/api/v1/tools',
            json={'name': 'iso.tool', 'description': 'A'},
            headers={'Authorization': f'Bearer {token_a}'},
        )
        tool_id = create_a.json()['id']
        response = await async_client.get(
            f'/api/v1/tools/{tool_id}',
            headers={'Authorization': f'Bearer {token_b}'},
        )
        assert response.status_code == 404


class TestToolExecution:
    """Tests for tool execution pipeline."""

    @pytest.mark.asyncio
    async def test_calc_evaluate(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'calc@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        create = await async_client.post(
            '/api/v1/tools',
            json={'name': 'calc.evaluate', 'description': 'Calc'},
            headers={'Authorization': f'Bearer {token}'},
        )
        _ = create.json()['id']
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'calc.evaluate', 'arguments': {'expression': '2 + 2'}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'ok'

    @pytest.mark.asyncio
    async def test_calc_evaluate_invalid_expression(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'calc2@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'calc.evaluate', 'description': 'Calc'},
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'calc.evaluate', 'arguments': {'expression': '__import__("os")'}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200 or response.status_code == 422

    @pytest.mark.asyncio
    async def test_unknown_tool_fails_closed(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'unk@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'unknown.tool', 'arguments': {}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 404 or response.status_code == 403

    @pytest.mark.asyncio
    async def test_disabled_tool_refuses(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'dis2@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        create = await async_client.post(
            '/api/v1/tools',
            json={'name': 'dis2.test', 'is_enabled': False},
            headers={'Authorization': f'Bearer {token}'},
        )
        _ = create.json()['id']
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'dis2.test', 'arguments': {}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code in (403, 404, 409)

    @pytest.mark.asyncio
    async def test_destructive_tool_requires_approval(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'appr@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'appr.test', 'is_destructive': True},
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'appr.test', 'arguments': {}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_external_tool_requires_approval(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'ext@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'ext.test', 'is_external': True},
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'ext.test', 'arguments': {}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 403


class TestToolValidation:
    """Tests for input/output schema validation."""

    @pytest.mark.asyncio
    async def test_input_validation_with_schema(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'val@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        response = await async_client.post(
            '/api/v1/tools',
            json={
                'name': 'val.test',
                'description': 'Validated',
                'input_schema': {
                    'type': 'object',
                    'properties': {
                        'name': {'type': 'string'},
                        'count': {'type': 'integer', 'minimum': 1},
                    },
                    'required': ['name'],
                },
            },
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 201

    @pytest.mark.asyncio
    async def test_schema_validation_rejects_invalid(self, async_client: AsyncClient):
        reg = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'val2@example.com', 'password': 'password123'},
        )
        token = reg.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={
                'name': 'val2.test',
                'input_schema': {
                    'type': 'object',
                    'properties': {'name': {'type': 'string'}},
                    'required': ['name'],
                },
            },
            headers={'Authorization': f'Bearer {token}'},
        )
        response = await async_client.post(
            '/api/v1/tools/execute',
            json={'tool_name': 'val2.test', 'arguments': {}},
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 422 or response.status_code == 400


class TestTenantIsolationTools:
    """Tests for tool tenant isolation."""

    @pytest.mark.asyncio
    async def test_tools_scoped_to_org(self, async_client: AsyncClient):
        reg_a = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'toolsA@example.com', 'password': 'password123'},
        )
        token_a = reg_a.json()['tokens']['access_token']
        reg_b = await async_client.post(
            '/api/v1/auth/register',
            json={'email': 'toolsB@example.com', 'password': 'password123'},
        )
        token_b = reg_b.json()['tokens']['access_token']
        await async_client.post(
            '/api/v1/tools',
            json={'name': 'iso.tools', 'description': 'A'},
            headers={'Authorization': f'Bearer {token_a}'},
        )
        response_a = await async_client.get(
            '/api/v1/tools',
            headers={'Authorization': f'Bearer {token_a}'},
        )
        assert len(response_a.json()) >= 1
        response_b = await async_client.get(
            '/api/v1/tools',
            headers={'Authorization': f'Bearer {token_b}'},
        )
        assert all(t['name'] != 'iso.tools' for t in response_b.json())
