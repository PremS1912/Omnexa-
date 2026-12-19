"""P25 — routing policy actually consulted on the agent path.

Before this, RoutingService.resolve_route existed and was tested in
isolation, but the P13 agent loop always used the AI_PROVIDER/AI_MODEL
selection; an org routing policy had no effect on any real call.
"""

from __future__ import annotations

import uuid

import pytest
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
from omnexa.domains.routing.models import RoutingAuditRecordModel
from omnexa.domains.routing.schemas import (
    ModelRoutingPolicyCreate,
    RoutingDecisionRequest,
    RoutingRuleCreate,
)
from omnexa.domains.routing.service import RoutingService


class RecordingAdapter(BaseProviderAdapter):
    provider_name = "test"
    is_test_double = True

    def __init__(self) -> None:
        self.requests: list[ChatCompletionRequest] = []

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        self.requests.append(request)
        return ChatCompletionResponse(
            content="routed answer",
            model=request.model,
            finish_reason="stop",
            usage={"prompt_tokens": 3, "completion_tokens": 2},
            tool_calls=[],
        )

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


async def _org(session: AsyncSession) -> uuid.UUID:
    org = Organization(name="P25 Org", slug=f"p25-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    return org.id


async def _policy(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    primary: str,
    fallbacks: list[str] | None = None,
    privacy_strict: bool = False,
    requires_privacy_local: bool = False,
) -> None:
    await RoutingService(session).create_policy(
        org_id,
        ModelRoutingPolicyCreate(
            name="agent-routing",
            is_default=True,
            is_active=True,
            privacy_strict=privacy_strict,
            rules=[
                RoutingRuleCreate(
                    priority=10,
                    role="reasoning",
                    primary_model_id=primary,
                    fallback_model_ids=fallbacks or [],
                    requires_privacy_local=requires_privacy_local,
                )
            ],
        ),
    )


def _service(session: AsyncSession, adapter: RecordingAdapter) -> AgentsService:
    gateway = GatewayService()
    gateway.register(adapter)
    return AgentsService(
        session,
        None,
        AgentRepository(session),
        gateway=gateway,
        provider_name="test",
        model_name="injected-model",
        app_env="test",
        routing_role="reasoning",
    )


async def _run(session: AsyncSession, service: AgentsService, org_id: uuid.UUID):
    definition = await service.create_definition(
        org_id,
        AgentDefinitionCreate(
            name="routed-agent",
            system_instructions="Answer briefly.",
            allowed_tools=[],
        ),
    )
    run = await service.create_run(org_id, definition.id, goal="Say hello")
    return await service.resume_run(run.id)


@pytest.mark.asyncio
async def test_routing_policy_selects_agent_model(session: AsyncSession) -> None:
    org_id = await _org(session)
    await _policy(session, org_id, primary="test/routed-model")
    adapter = RecordingAdapter()
    run = await _run(session, _service(session, adapter), org_id)

    assert run.status == "completed", run.error
    assert [r.model for r in adapter.requests] == ["routed-model"]
    assert run.result is not None
    assert run.result["routing"]["selected_model_id"] == "test/routed-model"
    assert run.result["routing"]["fallback_used"] is False
    audit = (
        (
            await session.execute(
                select(RoutingAuditRecordModel).where(
                    RoutingAuditRecordModel.organization_id == org_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audit) == 1
    assert audit[0].selected_model_id == "test/routed-model"


@pytest.mark.asyncio
async def test_routing_fallback_used_when_primary_provider_unregistered(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _policy(session, org_id, primary="groq/llama-3", fallbacks=["test/fallback-model"])
    adapter = RecordingAdapter()
    run = await _run(session, _service(session, adapter), org_id)

    assert run.status == "completed", run.error
    assert [r.model for r in adapter.requests] == ["fallback-model"]
    assert run.result is not None
    assert run.result["routing"]["fallback_used"] is True


@pytest.mark.asyncio
async def test_routed_provider_without_adapter_fails_closed(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _policy(session, org_id, primary="groq/llama-3")
    adapter = RecordingAdapter()
    run = await _run(session, _service(session, adapter), org_id)

    assert run.status == "failed"
    assert run.error is not None
    assert "agent.routing_provider_unavailable" in run.error
    assert adapter.requests == []  # never silently substituted


@pytest.mark.asyncio
async def test_production_without_policy_or_config_fails_closed(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from omnexa.core.config import settings

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "ai_provider", "")
    monkeypatch.setattr(settings, "ai_model", "")
    org_id = await _org(session)
    adapter = RecordingAdapter()
    run = await _run(session, _service(session, adapter), org_id)

    assert run.status == "failed"
    assert run.error is not None
    assert "routing.not_configured" in run.error
    assert adapter.requests == []


@pytest.mark.asyncio
async def test_privacy_strict_rejects_cloud_model_despite_flag(
    session: AsyncSession,
) -> None:
    """requires_privacy_local=True on a cloud model id is not proof."""
    from omnexa.domains.routing.exceptions import PrivacyViolationError

    org_id = await _org(session)
    await _policy(
        session,
        org_id,
        primary="cloud/big-model",
        privacy_strict=True,
        requires_privacy_local=True,
    )
    with pytest.raises(PrivacyViolationError):
        await RoutingService(session).resolve_route(
            org_id, RoutingDecisionRequest(role="reasoning")
        )


@pytest.mark.asyncio
async def test_configured_provider_is_default_outside_production(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dev with a real provider configured must not route to test-model."""
    from omnexa.core.config import settings

    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "ai_provider", "ollama")
    monkeypatch.setattr(settings, "ai_model", "llama3:3b")
    org_id = await _org(session)
    decision = await RoutingService(session).resolve_route(
        org_id, RoutingDecisionRequest(role="reasoning")
    )
    assert decision.selected_model_id == "ollama/llama3:3b"
    assert decision.selected_provider == "ollama"
