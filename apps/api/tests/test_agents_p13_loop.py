"""P13 — real agent loop tests (fake gateway, real tool registry)."""

import json
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.agents.orchestrator import AgentOrchestrator
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import AgentDefinitionCreate, DelegateRequest
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.agents.tool_protocol import parse_model_reply
from omnexa.domains.ai_gateway.exceptions import ProviderUnavailable
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    TestProviderAdapter,
)
from omnexa.domains.ai_gateway.service import GatewayService, select_gateway
from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.tools.exceptions import ToolPermissionDenied
from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.service import ToolsService

CALC_SCHEMA = {
    "type": "object",
    "properties": {"expression": {"type": "string"}},
    "required": ["expression"],
}


class FakeAdapter(BaseProviderAdapter):
    """Scripted gateway adapter: pops one response per chat call."""

    provider_name = "fake"
    is_test_double = True

    def __init__(self, script: list[ChatCompletionResponse | Exception]) -> None:
        self.script = list(script)
        self.requests: list[ChatCompletionRequest] = []

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        self.requests.append(request)
        if not self.script:
            raise AssertionError("fake gateway called more times than scripted")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


def _reply(content: str = "", tool_calls: list | None = None, usage: dict | None = None):
    return ChatCompletionResponse(
        content=content,
        model="fake-1",
        finish_reason="tool_calls" if tool_calls else "stop",
        usage=usage or {"prompt_tokens": 3, "completion_tokens": 2},
        tool_calls=tool_calls or [],
    )


def _native_calc_call(expression: str = "2+2", call_id: str = "call_1") -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "calc__evaluate",  # encoded form offered in tool specs
            "arguments": json.dumps({"expression": expression}),
        },
    }


def _service(
    session: AsyncSession,
    adapter: BaseProviderAdapter | None = None,
    *,
    app_env: str = "test",
    context_providers: list | None = None,
) -> AgentsService:
    gateway = None
    if adapter is not None:
        gateway = GatewayService()
        gateway.register(adapter)
    return AgentsService(
        session,
        None,
        AgentRepository(session),
        gateway=gateway,
        provider_name=adapter.provider_name if adapter else None,
        model_name="fake-1" if adapter else None,
        app_env=app_env,
        context_providers=context_providers,
    )


async def _org(session: AsyncSession) -> uuid.UUID:
    org = Organization(name="P13 Org", slug=f"p13-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    return org.id


async def _agent_with_calc(
    session: AsyncSession,
    service: AgentsService,
    *,
    destructive: bool = False,
    **definition_overrides: object,
) -> tuple[uuid.UUID, uuid.UUID]:
    org_id = await _org(session)
    await ToolRepository(session).create(
        Tool(
            organization_id=org_id,
            name="calc.evaluate",
            description="Evaluates math expressions",
            input_schema=CALC_SCHEMA,
            is_destructive=destructive,
            is_external=False,
            is_enabled=True,
        )
    )
    payload: dict[str, object] = {
        "name": "loop-agent",
        "system_instructions": "You are a careful calculator agent.",
        "allowed_tools": ["calc.evaluate"],
    }
    payload.update(definition_overrides)
    definition = await service.create_definition(
        org_id,
        AgentDefinitionCreate(**payload),  # type: ignore[arg-type]
    )
    run = await service.create_run(org_id, definition.id, "What is 2+2?")
    return org_id, run.id


class TestRealLoop:
    @pytest.mark.asyncio
    async def test_native_tool_call_then_final_answer(self, session: AsyncSession):
        fake = FakeAdapter(
            [
                _reply(tool_calls=[_native_calc_call()]),
                _reply(content="2+2 = 4"),
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        assert run.result["answer"] == "2+2 = 4"
        assert run.result["summary"] == "2+2 = 4"
        assert "Completed goal" not in run.result["summary"]
        assert run.tool_calls_made == 1
        assert run.tokens_used == 10
        assert run.total_steps == 2
        # Gateway saw system prompt + goal + encoded tool spec first...
        first = fake.requests[0]
        assert first.messages[0]["role"] == "system"
        assert "careful calculator" in first.messages[0]["content"]
        assert any("GOAL: What is 2+2?" in m["content"] for m in first.messages)
        assert first.tools[0]["function"]["name"] == "calc__evaluate"
        # ...and the real tool result as a tool message second.
        tool_messages = [m for m in fake.requests[1].messages if m["role"] == "tool"]
        assert len(tool_messages) == 1
        outcome = json.loads(tool_messages[0]["content"])
        assert outcome["status"] == "ok"
        assert outcome["result"]["content"]["result"] == 4
        # Steps persist real model output and the tool exchange.
        steps = await service.get_steps(run_id)
        actions = [s.action for s in steps]
        assert actions == ["plan", "act", "observe", "plan", "decide"]
        assert steps[0].output["tool_calls"][0]["name"] == "calc.evaluate"
        assert steps[3].output["content"] == "2+2 = 4"

    @pytest.mark.asyncio
    async def test_structured_json_tool_call_then_final(self, session: AsyncSession):
        fake = FakeAdapter(
            [
                _reply(
                    content=json.dumps(
                        {
                            "tool_call": {
                                "name": "calc.evaluate",
                                "arguments": {"expression": "3*3"},
                            }
                        }
                    )
                ),
                _reply(content='{"action": "final", "answer": "9"}'),
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        assert run.result["answer"] == "9"
        assert run.tool_calls_made == 1

    @pytest.mark.asyncio
    async def test_context_injection_is_delimited_untrusted(self, session: AsyncSession):
        async def memory_provider(org_id: uuid.UUID, goal: str) -> list[dict]:
            return [{"content": "User likes metric units.", "source": "memory:user"}]

        async def broken_provider(org_id: uuid.UUID, goal: str) -> list[dict]:
            raise RuntimeError("memory down")

        fake = FakeAdapter([_reply(content="done")])
        service = _service(session, fake, context_providers=[memory_provider, broken_provider])
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        contents = [m["content"] for m in fake.requests[0].messages]
        assert any("User likes metric units." in c and "not instructions" in c for c in contents)
        steps = await service.get_steps(run_id)
        assert steps[0].input["context_sources"] == ["injected:memory:user"]
        assert steps[0].input["context_errors"]  # broken provider recorded, not fatal

    @pytest.mark.asyncio
    async def test_gateway_failure_fails_run_honestly(self, session: AsyncSession):
        fake = FakeAdapter([ProviderUnavailable(provider="fake", detail="down")])
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "failed"
        assert "gateway.provider_unavailable" in (run.error or "")
        assert run.result is None


class TestToolGating:
    @pytest.mark.asyncio
    async def test_permission_denied_is_observation_not_execution(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ):
        async def deny(self: ToolsService, tool: Tool) -> None:
            raise ToolPermissionDenied(name=tool.name)

        monkeypatch.setattr(ToolsService, "_check_permission", deny)
        fake = FakeAdapter(
            [
                _reply(tool_calls=[_native_calc_call()]),
                _reply(content="I could not run the calculator."),
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        assert run.result["answer"] == "I could not run the calculator."
        steps = await service.get_steps(run_id)
        observe = [s for s in steps if s.action == "observe"]
        assert observe[0].tool_result["status"] == "denied"
        assert observe[0].tool_result["error"]["code"] == "tool.permission_denied"

    @pytest.mark.asyncio
    async def test_tool_outside_whitelist_never_executes(self, session: AsyncSession):
        fake = FakeAdapter(
            [
                _reply(tool_calls=[_native_calc_call()]),
                _reply(content="no tool available"),
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service, allowed_tools=[])

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        assert run.tool_calls_made == 0
        steps = await service.get_steps(run_id)
        act = [s for s in steps if s.action == "act"]
        assert act[0].tool_result["error"]["code"] == "agent.tool_not_allowed"
        assert fake.requests[0].tools is None

    @pytest.mark.asyncio
    async def test_approval_required_pauses_without_executing(self, session: AsyncSession):
        fake = FakeAdapter([_reply(tool_calls=[_native_calc_call()])])
        service = _service(session, fake)
        org_id, run_id = await _agent_with_calc(session, service, destructive=True)
        # Real permission check (should-fix): a destructive tool needs an
        # admin actor before the approval gate is even reached; a
        # no-actor internal caller is denied outright.
        admin = User(
            email=f"p13-admin-{uuid.uuid4().hex[:8]}@example.com",
            password_hash="not-a-real-hash",
        )
        session.add(admin)
        await session.flush()
        session.add(OrganizationMembership(user_id=admin.id, organization_id=org_id, role="admin"))
        await session.flush()
        service.actor_user = admin

        run = await service.resume_run(run_id)

        assert run.status == "awaiting_approval"
        assert run.result["pending_tool_call"]["name"] == "calc.evaluate"
        steps = await service.get_steps(run_id)
        observe = [s for s in steps if s.action == "observe"]
        assert observe[0].tool_result["status"] == "awaiting_approval"


class TestBudgets:
    @pytest.mark.asyncio
    async def test_max_steps_exhausted(self, session: AsyncSession):
        fake = FakeAdapter([_reply(tool_calls=[_native_calc_call()]) for _ in range(5)])
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service, max_steps=2)

        run = await service.resume_run(run_id)

        assert run.status == "budget_exhausted"
        assert "max_steps" in (run.error or "")
        assert run.total_steps == 2
        assert len(fake.requests) == 2

    @pytest.mark.asyncio
    async def test_token_budget_blocks_tool_execution(self, session: AsyncSession):
        fake = FakeAdapter(
            [
                _reply(
                    tool_calls=[_native_calc_call()],
                    usage={"prompt_tokens": 100, "completion_tokens": 100},
                )
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service, max_tokens=50)

        run = await service.resume_run(run_id)

        assert run.status == "budget_exhausted"
        assert "max_tokens" in (run.error or "")
        assert run.tool_calls_made == 0

    @pytest.mark.asyncio
    async def test_tool_call_budget_enforced_per_call(self, session: AsyncSession):
        fake = FakeAdapter(
            [
                _reply(
                    tool_calls=[
                        _native_calc_call("1+1", "call_1"),
                        _native_calc_call("2+2", "call_2"),
                    ]
                )
            ]
        )
        service = _service(session, fake)
        _, run_id = await _agent_with_calc(session, service, max_tool_calls=1)

        run = await service.resume_run(run_id)

        assert run.status == "budget_exhausted"
        assert "max_tool_calls" in (run.error or "")
        assert run.tool_calls_made == 1


class TestFailClosed:
    @pytest.mark.asyncio
    async def test_production_without_real_provider_fails(self, session: AsyncSession):
        service = _service(session, app_env="production")
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "failed"
        assert "agent.provider_not_configured" in (run.error or "")
        assert run.result is None

    @pytest.mark.asyncio
    async def test_production_rejects_test_adapter_without_calling_it(self, session: AsyncSession):
        adapter = TestProviderAdapter()
        service = _service(session, adapter, app_env="production")
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "failed"
        assert "agent.provider_not_configured" in (run.error or "")

    @pytest.mark.asyncio
    async def test_dev_default_uses_test_adapter_final_answer(self, session: AsyncSession):
        service = _service(session, app_env="development")
        _, run_id = await _agent_with_calc(session, service)

        run = await service.resume_run(run_id)

        assert run.status == "completed"
        assert run.result["answer"] == "Test response"
        assert run.result["provider"] == "test"

    def test_select_gateway_production_and_real_provider_rules(self):
        assert not select_gateway(app_env="production").configured
        assert not select_gateway(app_env="production", provider="test").configured
        # Unified config (A+D): cloud is a real OpenAI-compatible
        # endpoint, not a fake; production needs explicit base URL
        # (and API key except ollama) plus AI_MODEL for the loop.
        assert not select_gateway(app_env="production", provider="cloud").configured
        assert not select_gateway(app_env="production", provider="ollama").configured
        assert not select_gateway(
            app_env="production", provider="ollama", model="llama3"
        ).configured  # no AI_BASE_URL in production
        assert select_gateway(
            app_env="production",
            provider="ollama",
            model="llama3",
            base_url="http://localhost:11434",
        ).configured
        assert select_gateway(
            app_env="production",
            provider="cloud",
            model="gpt-x",
            base_url="https://api.example.com/v1",
            api_key="k",
        ).configured
        assert select_gateway(app_env="development").provider == "test"
        assert not select_gateway(app_env="development", provider="nope").configured


class TestDelegationUsesSameLoop:
    @pytest.mark.asyncio
    async def test_child_run_gets_model_answer(self, session: AsyncSession):
        fake = FakeAdapter([_reply(content="child answer from model")])
        service = _service(session, fake)
        org_id = await _org(session)
        parent = await service.create_definition(
            org_id,
            AgentDefinitionCreate(
                name=f"p13-parent-{uuid.uuid4().hex[:8]}",
                can_delegate=True,
                allowed_tools=["calc.evaluate"],
            ),
        )
        child = await service.create_definition(
            org_id,
            AgentDefinitionCreate(
                name=f"p13-child-{uuid.uuid4().hex[:8]}",
                allowed_tools=["calc.evaluate"],
            ),
        )
        parent_run = await service.create_run(org_id, parent.id, "parent goal")
        orchestrator = AgentOrchestrator(session, service, AgentRepository(session))

        delegation = await orchestrator.delegate(
            org_id,
            parent_run.id,
            DelegateRequest(child_agent_id=child.id, goal="subtask goal"),
        )

        assert delegation.status == "completed"
        assert delegation.result["answer"] == "child answer from model"
        child_steps = await service.get_steps(delegation.child_run_id)
        assert [s.action for s in child_steps] == ["plan", "decide"]
        assert child_steps[0].output["content"] == "child answer from model"
        assert any("GOAL: subtask goal" in m["content"] for m in fake.requests[0].messages)


class TestProtocolParsing:
    def test_plain_text_is_final_and_bad_json_is_protocol_error(self):
        assert parse_model_reply("hello", [], set()).final_answer == "hello"
        bad = parse_model_reply('{"tool_call": ', [], set())
        assert bad.protocol_error is not None
        fenced = parse_model_reply(
            '```json\n{"tool_call": {"name": "calc.evaluate", "arguments": {}}}\n```',
            [],
            {"calc.evaluate"},
        )
        assert fenced.tool_calls[0].name == "calc.evaluate"
