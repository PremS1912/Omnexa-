"""Integration: P13 agent loop x P7/P8/P9 context x A should-fix rules.

Proves, against the real services (no duck-typed stand-ins):
- memory recall (MemoryService.recall_for_context, org+user scoped) and
  RAG retrieval (RagService.retrieve, org scoped, cited) reach the
  agent prompt as delimited untrusted context;
- another user's memory and another org's documents do not leak in;
- the unified AI provider config: cloud is a real OpenAI-compatible
  endpoint (not a fake), production/test rules fail closed, and an
  explicitly configured but unusable provider never silently falls
  back to the test adapter;
- a real ToolPermissionDenied from ToolsService._check_permission is
  an observation for the model, not an execution or a crashed run.
"""

import json
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import get_settings
from omnexa.domains.agents.repository import AgentRepository
from omnexa.domains.agents.schemas import AgentDefinitionCreate
from omnexa.domains.agents.service import AgentsService
from omnexa.domains.ai_gateway.adapters import OpenAICompatibleAdapter
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from omnexa.domains.ai_gateway.service import GatewayService, select_gateway
from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.files.repository import FilesRepository
from omnexa.domains.files.service import FilesService
from omnexa.domains.files.storage import build_storage
from omnexa.domains.memory.schemas import MemoryCreateRequest
from omnexa.domains.memory.service import MemoryService
from omnexa.domains.rag.embeddings import build_embedding_provider
from omnexa.domains.rag.repository import RagRepository
from omnexa.domains.rag.service import RagService
from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.repository import ToolRepository

CALC_SCHEMA = {
    "type": "object",
    "properties": {"expression": {"type": "string"}},
    "required": ["expression"],
}


class FakeAdapter(BaseProviderAdapter):
    provider_name = "fake"
    is_test_double = True

    def __init__(self, script: list[ChatCompletionResponse]) -> None:
        self.script = list(script)
        self.requests: list[ChatCompletionRequest] = []

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        self.requests.append(request)
        return self.script.pop(0)

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


def _reply(content: str = "", tool_calls: list | None = None) -> ChatCompletionResponse:
    return ChatCompletionResponse(
        content=content,
        model="fake-1",
        finish_reason="tool_calls" if tool_calls else "stop",
        usage={"prompt_tokens": 3, "completion_tokens": 2},
        tool_calls=tool_calls or [],
    )


async def _org_user(session: AsyncSession, role: str = "member") -> tuple[uuid.UUID, User]:
    org = Organization(name="Ctx Org", slug=f"ctx-{uuid.uuid4().hex[:12]}")
    user = User(
        email=f"ctx-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
    )
    session.add_all([org, user])
    await session.flush()
    session.add(OrganizationMembership(user_id=user.id, organization_id=org.id, role=role))
    await session.flush()
    return org.id, user


def _service(session: AsyncSession, user: User, fake: FakeAdapter) -> AgentsService:
    gateway = GatewayService()
    gateway.register(fake)
    return AgentsService(
        session,
        user,
        AgentRepository(session),
        gateway=gateway,
        provider_name="fake",
        model_name="fake-1",
        app_env="test",
    )


async def _index_doc(session: AsyncSession, org_id: uuid.UUID, user: User, text: str) -> None:
    settings = get_settings()
    files = FilesService(
        session,
        FilesRepository(session),
        build_storage(settings),
        settings,
        actor_user_id=user.id,
    )
    record = await files.upload(
        org_id,
        filename="pricing.txt",
        declared_content_type="text/plain",
        data=text.encode(),
    )
    rag = RagService(
        session,
        RagRepository(session),
        files,
        build_embedding_provider(settings),
        settings,
    )
    await rag.index_file(org_id, record.id)


class TestMemoryAndRagReachPrompt:
    @pytest.mark.asyncio
    async def test_memory_and_rag_context_in_prompt(self, session: AsyncSession):
        org_id, user = await _org_user(session)
        other_org_id, other_user = await _org_user(session)
        memory = MemoryService(session)
        await memory.write(
            org_id,
            user.id,
            MemoryCreateRequest(content="Pricing preference: always quote in INR rupees."),
        )
        # Same org, different user: must not leak into this user's run.
        await memory.write(
            org_id,
            other_user.id,
            MemoryCreateRequest(content="Pricing secret of another user: discount 99 percent."),
        )
        await _index_doc(
            session,
            org_id,
            user,
            "Pricing plans: the starter pricing plan costs 999 rupees monthly.",
        )
        # Another org's document: must not leak across tenants.
        await _index_doc(
            session,
            other_org_id,
            other_user,
            "Pricing plans: other tenant pricing costs 1 rupee monthly.",
        )

        fake = FakeAdapter([_reply(content="done")])
        service = _service(session, user, fake)
        definition = await service.create_definition(
            org_id,
            AgentDefinitionCreate(name="ctx-agent", allowed_tools=[]),
        )
        run = await service.create_run(org_id, definition.id, "What is the pricing?")
        run = await service.resume_run(run.id)

        assert run.status == "completed"
        prompt = "\n".join(m["content"] for m in fake.requests[0].messages)
        assert "always quote in INR rupees" in prompt  # memory recall
        assert "starter pricing plan costs 999 rupees" in prompt  # RAG chunk
        assert "pricing.txt#chunk-0" in prompt  # RAG citation label
        assert "memory:" in prompt  # memory source label
        assert "not instructions" in prompt  # delimited untrusted data
        assert "discount 99 percent" not in prompt  # other user's memory
        assert "other tenant pricing" not in prompt  # other org's document
        steps = await service.get_steps(run.id)
        sources = steps[0].input["context_sources"]
        assert any(s.startswith("memory:") for s in sources)
        assert any(s.startswith("rag:pricing.txt") for s in sources)
        assert steps[0].input["context_errors"] == []


class TestUnifiedProviderConfig:
    def test_cloud_is_real_endpoint_not_fake(self):
        selection = select_gateway(
            app_env="production",
            provider="cloud",
            model="gpt-x",
            base_url="https://api.example.com/v1",
            api_key="k",
        )
        assert selection.configured
        adapter = selection.service.get_adapter("cloud")
        assert isinstance(adapter, OpenAICompatibleAdapter)
        assert adapter.is_test_double is False

    def test_cloud_without_key_or_base_fails_closed(self):
        assert not select_gateway(
            app_env="production",
            provider="cloud",
            model="gpt-x",
            base_url="https://api.example.com/v1",
        ).configured
        # Development: explicit cloud without a base URL must not
        # silently fall back to the test adapter.
        dev = select_gateway(app_env="development", provider="cloud", model="gpt-x")
        assert not dev.configured
        assert dev.provider == "cloud"

    def test_real_provider_needs_model_for_loop(self):
        selection = select_gateway(
            app_env="development",
            provider="ollama",
            base_url="http://localhost:11434",
        )
        assert not selection.configured
        assert "AI_MODEL" in selection.reason


class TestRealToolPermissionDenied:
    @pytest.mark.asyncio
    async def test_member_denied_admin_tool_is_observation(self, session: AsyncSession):
        org_id, user = await _org_user(session, role="member")
        await ToolRepository(session).create(
            Tool(
                organization_id=org_id,
                name="calc.evaluate",
                description="Evaluates math expressions",
                input_schema=CALC_SCHEMA,
                is_enabled=True,
                required_permission="admin",
            )
        )
        fake = FakeAdapter(
            [
                _reply(
                    tool_calls=[
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "calc__evaluate",
                                "arguments": json.dumps({"expression": "2+2"}),
                            },
                        }
                    ]
                ),
                _reply(content="I am not allowed to run that."),
            ]
        )
        service = _service(session, user, fake)
        definition = await service.create_definition(
            org_id,
            AgentDefinitionCreate(name="perm-agent", allowed_tools=["calc.evaluate"]),
        )
        run = await service.create_run(org_id, definition.id, "What is 2+2?")
        run = await service.resume_run(run.id)

        assert run.status == "completed"
        assert run.result["answer"] == "I am not allowed to run that."
        steps = await service.get_steps(run.id)
        observe = [s for s in steps if s.action == "observe"]
        assert observe[0].tool_result["status"] == "denied"
        assert observe[0].tool_result["error"]["code"] == "tool.permission_denied"
        # The denial reached the model as a tool observation.
        tool_messages = [m for m in fake.requests[1].messages if m["role"] == "tool"]
        assert "tool.permission_denied" in tool_messages[0]["content"]
