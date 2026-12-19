"""P24 — workflow actions delegate to real subsystems, no fake success.

Before this, an agent action without agent_id returned
``{"status": "completed", "result": "Agent executed with prompt: ..."}``,
an integration action without a connection returned ``simulated``, an
unknown intelligence task returned ``completed``, and any unknown
action kind returned a generic ``completed`` payload. An agent action
with an id only created a run row and never executed the loop.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import AgentDefinitionCreate
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.auth.models import Organization
from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.workflows.engine import WorkflowEngine
from omnexa.domains.workflows.models import WorkflowApprovalModel
from omnexa.domains.workflows.schemas import (
    WorkflowDefinitionCreate,
    WorkflowRunTriggerRequest,
)
from omnexa.domains.workflows.service import WorkflowService


class FakeAdapter(BaseProviderAdapter):
    provider_name = "fake"
    is_test_double = True

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        return ChatCompletionResponse(
            content="workflow agent answer",
            model="fake-1",
            finish_reason="stop",
            usage={"prompt_tokens": 3, "completion_tokens": 2},
            tool_calls=[],
        )

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


async def _org(session: AsyncSession) -> uuid.UUID:
    org = Organization(name="P24 Org", slug=f"p24-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    return org.id


async def _run_workflow(
    session: AsyncSession,
    org_id: uuid.UUID,
    steps: list[dict[str, Any]],
    *,
    engine: WorkflowEngine | None = None,
) -> Any:
    service = WorkflowService(session, engine=engine) if engine else WorkflowService(session)
    definition = await service.create_definition(
        org_id,
        WorkflowDefinitionCreate(
            name=f"wf-{uuid.uuid4().hex[:8]}",
            trigger_type="manual",
            steps=steps,
        ),
    )
    return await service.trigger_workflow(
        org_id, definition.id, WorkflowRunTriggerRequest(sync=True)
    )


def _action_step(config: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"id": "s1", "name": "Action", "type": "action", "config": config}]


@pytest.mark.asyncio
async def test_tool_action_executes_real_tool(session: AsyncSession) -> None:
    org_id = await _org(session)
    await ToolRepository(session).create(
        Tool(
            organization_id=org_id,
            name="calc.evaluate",
            description="Evaluates math expressions",
            input_schema={
                "type": "object",
                "properties": {"expression": {"type": "string"}},
                "required": ["expression"],
            },
            is_destructive=False,
            is_external=False,
            is_enabled=True,
        )
    )
    run = await _run_workflow(
        session,
        org_id,
        _action_step(
            {
                "action_kind": "tool",
                "tool_name": "calc.evaluate",
                "parameters": {"expression": "6*7"},
            }
        ),
    )
    assert run.status == "completed", run.error
    assert run.context["s1"]["status"] == "ok"
    assert run.context["s1"]["result"] == {"result": 42}


@pytest.mark.asyncio
async def test_agent_action_actually_runs_agent_loop(session: AsyncSession) -> None:
    org_id = await _org(session)
    gateway = GatewayService()
    gateway.register(FakeAdapter())
    agents = AgentsService(
        session,
        None,
        AgentRepository(session),
        gateway=gateway,
        provider_name="fake",
        model_name="fake-1",
        app_env="test",
    )
    definition = await agents.create_definition(
        org_id,
        AgentDefinitionCreate(
            name="wf-agent",
            system_instructions="Answer briefly.",
            allowed_tools=[],
        ),
    )
    engine = WorkflowEngine(session, agents_service=agents)
    run = await _run_workflow(
        session,
        org_id,
        _action_step(
            {
                "action_kind": "agent",
                "agent_id": str(definition.id),
                "prompt": "Say hello",
            }
        ),
        engine=engine,
    )
    assert run.status == "completed", run.error
    assert run.context["s1"]["status"] == "completed"
    assert run.context["s1"]["result"] == "workflow agent answer"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "config",
    [
        {"action_kind": "agent", "prompt": "no id"},
        {"action_kind": "integration", "action_key": "github.issue.read"},
        {"action_kind": "integration", "connection_id": str(uuid.uuid4())},
        {"action_kind": "intelligence", "task": "teleport"},
        {"action_kind": "custom", "message": "old fake kind"},
        {"action_kind": "webhook", "url": "https://example.com/hook"},
        {"message": "no kind at all"},
    ],
)
async def test_undelegatable_actions_fail_not_fake_succeed(
    session: AsyncSession, config: dict[str, Any]
) -> None:
    org_id = await _org(session)
    try:
        run = await _run_workflow(session, org_id, _action_step(config))
    except ValidationError as exc:
        # Unknown action kinds are now rejected at definition time
        # (fail closed even earlier); never a fake success either way.
        assert "unknown action_kind" in str(exc)
        return
    assert run.status == "failed"
    assert run.error is not None
    assert run.error["code"] == "workflow.invalid_step"


@pytest.mark.asyncio
async def test_record_action_is_explicit_pass(session: AsyncSession) -> None:
    org_id = await _org(session)
    run = await _run_workflow(
        session,
        org_id,
        _action_step({"action_kind": "record", "note": "checkpoint"}),
    )
    assert run.status == "completed", run.error
    assert run.context["s1"]["status"] == "recorded"
    assert run.context["s1"]["payload"] == {"note": "checkpoint"}


@pytest.mark.asyncio
async def test_waiting_approval_not_reexecuted(session: AsyncSession) -> None:
    org_id = await _org(session)
    service = WorkflowService(session)
    definition = await service.create_definition(
        org_id,
        WorkflowDefinitionCreate(
            name=f"wf-{uuid.uuid4().hex[:8]}",
            trigger_type="manual",
            steps=[
                {"id": "gate", "name": "Gate", "type": "approval", "config": {}},
                {
                    "id": "after",
                    "name": "After",
                    "type": "action",
                    "config": {"action_kind": "record", "done": True},
                },
            ],
        ),
    )
    run = await service.trigger_workflow(
        org_id, definition.id, WorkflowRunTriggerRequest(sync=True)
    )
    assert run.status == "waiting_approval"
    # Re-executing while waiting must not create a second approval.
    again = await service.execute_run(org_id, run.id)
    assert again.status == "waiting_approval"
    approvals = (
        (
            await session.execute(
                select(WorkflowApprovalModel).where(WorkflowApprovalModel.organization_id == org_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(approvals) == 1
