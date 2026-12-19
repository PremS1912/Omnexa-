"""P14 — Multi-agent orchestration tests."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.exceptions import AgentError
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.service import AgentsService


async def _register(client: AsyncClient, email: str) -> str:
    # Delegation commits, so rows survive the per-test rollback; keep emails unique.
    local, _, domain = email.partition("@")
    email = f"{local}-{uuid.uuid4().hex[:8]}@{domain}"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


async def _agent(client: AsyncClient, token: str, **overrides: object) -> str:
    payload: dict[str, object] = {"name": f"agent-{uuid.uuid4().hex[:8]}"}
    payload.update(overrides)
    response = await client.post(
        "/api/v1/agents", json=payload, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def _run(client: AsyncClient, token: str, agent_id: str) -> str:
    response = await client.post(
        f"/api/v1/agents/{agent_id}/runs",
        json={"goal": "parent goal", "execute": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 202, response.text
    return str(response.json()["id"])


async def _parent_and_child(
    client: AsyncClient, email: str, **parent_overrides: object
) -> tuple[str, str, str]:
    token = await _register(client, email)
    parent_payload: dict[str, object] = {
        "can_delegate": True,
        "allowed_tools": ["calc.evaluate", "db.query_read"],
    }
    parent_payload.update(parent_overrides)
    parent_id = await _agent(client, token, **parent_payload)
    child_id = await _agent(
        client, token, can_delegate=True, allowed_tools=["calc.evaluate", "web.search"]
    )
    run_id = await _run(client, token, parent_id)
    return token, run_id, child_id


class TestDelegation:
    @pytest.mark.asyncio
    async def test_delegate_happy_path_scopes_tools_and_persists(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14happy@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "compute the thing"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201, response.text
        delegation = response.json()
        assert delegation["status"] == "completed"
        # Intersection of parent and child whitelists only.
        assert delegation["scoped_tools"] == ["calc.evaluate"]
        assert delegation["result"]["status"] == "completed"

        children = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/children",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert children.status_code == 200
        assert len(children.json()) == 1
        child = children.json()[0]
        assert child["parent_run_id"] == run_id
        assert child["root_run_id"] == run_id
        assert child["depth"] == 1
        assert child["status"] == "completed"

        delegations = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/delegations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert len(delegations.json()) == 1

        steps = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/steps",
            headers={"Authorization": f"Bearer {token}"},
        )
        actions = [step["action"] for step in steps.json()]
        assert "delegate" in actions
        assert "delegate_done" in actions

    @pytest.mark.asyncio
    async def test_delegate_rejected_when_can_delegate_false(self, async_client: AsyncClient):
        token = await _register(async_client, "p14nodelegate@example.com")
        parent_id = await _agent(async_client, token)  # can_delegate defaults to False
        child_id = await _agent(async_client, token)
        run_id = await _run(async_client, token, parent_id)
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400
        assert response.json()["code"] == "agent.delegation_not_allowed"

    @pytest.mark.asyncio
    async def test_requested_tool_outside_parent_scope_rejected(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14scope@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={
                "child_agent_id": child_id,
                "goal": "subtask",
                "scoped_tools": ["web.search"],  # child has it, parent does not
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400
        assert response.json()["code"] == "agent.delegation_scope"

    @pytest.mark.asyncio
    async def test_budget_caps_never_exceed_parent_remaining(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(
            async_client, "p14budget@example.com", max_steps=2
        )
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask", "max_steps": 10},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201, response.text
        assert response.json()["budget_caps"]["max_steps"] == 2

    @pytest.mark.asyncio
    async def test_depth_limit(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14depth@example.com")
        current_run = run_id
        for _ in range(3):  # depths 1, 2, 3 are allowed
            response = await async_client.post(
                f"/api/v1/agents/runs/{current_run}/delegate",
                json={"child_agent_id": child_id, "goal": "nested", "execute": False},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 201, response.text
            current_run = response.json()["child_run_id"]
        response = await async_client.post(
            f"/api/v1/agents/runs/{current_run}/delegate",
            json={"child_agent_id": child_id, "goal": "too deep", "execute": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400
        assert response.json()["code"] == "agent.delegation_limit"

    @pytest.mark.asyncio
    async def test_fan_out_limit(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14fanout@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/orchestrate",
            json={
                "mode": "sequential",
                "delegations": [
                    {"child_agent_id": child_id, "goal": f"sub {i}", "execute": False}
                    for i in range(6)
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400
        assert response.json()["code"] == "agent.delegation_limit"

    @pytest.mark.asyncio
    async def test_timeout_recorded_and_parent_survives(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14timeout@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "slow", "timeout_seconds": 0},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "timeout"
        parent = await async_client.get(
            f"/api/v1/agents/runs/{run_id}", headers={"Authorization": f"Bearer {token}"}
        )
        assert parent.json()["status"] == "running"

    @pytest.mark.asyncio
    async def test_child_failure_recorded_and_parent_survives(
        self, async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ):
        async def boom(self: AgentsService, run: object, limits: object = None) -> None:
            raise RuntimeError("child exploded")

        monkeypatch.setattr(AgentsService, "_run_loop", boom)
        token, run_id, child_id = await _parent_and_child(async_client, "p14fail@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "failed"
        assert "child exploded" in response.json()["error"]
        parent = await async_client.get(
            f"/api/v1/agents/runs/{run_id}", headers={"Authorization": f"Bearer {token}"}
        )
        assert parent.json()["status"] == "running"

    @pytest.mark.asyncio
    async def test_cancel_parent_cancels_children(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14cancel@example.com")
        delegated = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask", "execute": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert delegated.status_code == 201, delegated.text
        cancel = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/cancel",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert cancel.status_code == 200
        children = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/children",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert children.json()[0]["status"] == "cancelled"
        delegations = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/delegations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert delegations.json()[0]["status"] == "cancelled"

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14isoa@example.com")
        other = await _register(async_client, "p14isob@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask"},
            headers={"Authorization": f"Bearer {other}"},
        )
        # Cross-tenant run: indistinguishable 404.
        assert response.status_code == 404
        assert response.json()["code"] == "agent.run_not_found"
        listed = await async_client.get(
            f"/api/v1/agents/runs/{run_id}/delegations",
            headers={"Authorization": f"Bearer {other}"},
        )
        assert listed.status_code == 404

    @pytest.mark.asyncio
    async def test_tool_outside_delegation_scope_blocked(
        self, async_client: AsyncClient, session: AsyncSession
    ):
        token, run_id, child_id = await _parent_and_child(async_client, "p14tool@example.com")
        delegated = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/delegate",
            json={"child_agent_id": child_id, "goal": "subtask", "execute": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        child_run_id = uuid.UUID(delegated.json()["child_run_id"])
        repo = AgentRepository(session)
        child_run = await repo.get_run(child_run_id)
        assert child_run is not None
        service = AgentsService(session, None, repo)
        with pytest.raises(AgentError) as excinfo:
            await service.execute_tool_step(child_run, "web.search", {})
        assert excinfo.value.code == "agent.tool_not_in_delegation_scope"


class TestOrchestration:
    @pytest.mark.asyncio
    async def test_orchestrate_sequential(self, async_client: AsyncClient):
        token, run_id, child_id = await _parent_and_child(async_client, "p14seq@example.com")
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/orchestrate",
            json={
                "mode": "sequential",
                "delegations": [
                    {"child_agent_id": child_id, "goal": "first"},
                    {"child_agent_id": child_id, "goal": "second"},
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["completed"] == 2
        assert body["failed"] == 0
        assert len(body["delegations"]) == 2

    @pytest.mark.asyncio
    async def test_orchestrate_parallel(self, async_client: AsyncClient, session: AsyncSession):
        token, run_id, child_id = await _parent_and_child(async_client, "p14par@example.com")
        await session.commit()  # parallel workers use their own sessions
        response = await async_client.post(
            f"/api/v1/agents/runs/{run_id}/orchestrate",
            json={
                "mode": "parallel",
                "delegations": [
                    {"child_agent_id": child_id, "goal": "first"},
                    {"child_agent_id": child_id, "goal": "second"},
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["completed"] == 2
