"""P25 — routing policy consulted on the chat path (not only agents).

Explicit provider/model in the request is a caller override and skips
routing; otherwise the org policy decides, and a routed provider with
no registered adapter fails closed (honest ``unavailable`` reply).
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.auth.models import Organization
from omnexa.domains.conversations.chat import ChatService
from omnexa.domains.conversations.models import Conversation
from omnexa.domains.conversations.schemas import MessageCreate
from omnexa.domains.routing.schemas import (
    ModelRoutingPolicyCreate,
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
            content="routed chat answer",
            model=request.model,
            finish_reason="stop",
            usage={"prompt_tokens": 2, "completion_tokens": 2},
            tool_calls=[],
        )

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]


async def _setup(session: AsyncSession, primary: str) -> tuple[uuid.UUID, uuid.UUID]:
    org = Organization(name="P25 Chat Org", slug=f"p25chat-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    conv = Conversation(organization_id=org.id, title="Chat")
    session.add(conv)
    await session.flush()
    await RoutingService(session).create_policy(
        org.id,
        ModelRoutingPolicyCreate(
            name="chat-routing",
            is_default=True,
            is_active=True,
            rules=[
                RoutingRuleCreate(
                    priority=1,
                    role="reasoning",
                    primary_model_id=primary,
                    fallback_model_ids=[],
                )
            ],
        ),
    )
    return org.id, conv.id


def _service(adapter: RecordingAdapter, session: AsyncSession) -> ChatService:
    gateway = GatewayService(default_provider="test", default_model="gateway-default")
    gateway.register(adapter)
    return ChatService(gateway, session=session, routing_role="reasoning")


@pytest.mark.asyncio
async def test_chat_uses_routed_model(session: AsyncSession) -> None:
    org_id, conv_id = await _setup(session, "test/routed-chat-model")
    adapter = RecordingAdapter()
    result = await _service(adapter, session).create_message_with_reply(
        org_id,
        MessageCreate(conversation_id=conv_id, role="user", content="hi"),
    )
    assert result.reply_status == "complete"
    assert result.reply is not None
    assert result.reply.model == "routed-chat-model"
    assert adapter.requests[0].model == "routed-chat-model"
    assert result.reply.metadata["routing"]["selected_model_id"] == "test/routed-chat-model"


@pytest.mark.asyncio
async def test_chat_explicit_model_skips_routing(session: AsyncSession) -> None:
    org_id, conv_id = await _setup(session, "test/routed-chat-model")
    adapter = RecordingAdapter()
    result = await _service(adapter, session).create_message_with_reply(
        org_id,
        MessageCreate(
            conversation_id=conv_id,
            role="user",
            content="hi",
            provider="test",
            model="explicit-model",
        ),
    )
    assert result.reply_status == "complete"
    assert adapter.requests[0].model == "explicit-model"
    assert result.reply is not None
    assert "routing" not in (result.reply.metadata or {})


@pytest.mark.asyncio
async def test_chat_routed_unregistered_provider_fails_closed(session: AsyncSession) -> None:
    org_id, conv_id = await _setup(session, "nope/some-model")
    adapter = RecordingAdapter()
    result = await _service(adapter, session).create_message_with_reply(
        org_id,
        MessageCreate(conversation_id=conv_id, role="user", content="hi"),
    )
    assert result.reply_status == "unavailable"
    assert result.reply is not None
    assert not result.reply.content
    assert adapter.requests == []
