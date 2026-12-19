"""AI Gateway domain - provider abstraction."""

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any

from omnexa.domains.ai_gateway.exceptions import (
    GatewayError,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderBusy,
    ProviderContentFiltered,
    ProviderContextOverflow,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
)


class GatewayErrorMapping:
    """Maps provider-specific errors to typed GatewayErrors."""

    @staticmethod
    def from_exception(exc: Exception, provider: str) -> GatewayError:
        if isinstance(exc, GatewayError):
            if not exc.provider:
                exc.provider = provider
            return exc
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            return ProviderTimeout(provider=provider, detail=str(exc))
        if (
            "connection refused" in msg
            or "connect error" in msg
            or "unavailable" in msg
            or "not running" in msg
            or "not reachable" in msg
            or "cannot connect" in msg
            or "503" in msg
        ):
            return ProviderUnavailable(provider=provider, detail=str(exc))
        if "rate" in msg or "limit" in msg or "429" in msg:
            return ProviderRateLimited(provider=provider, detail=str(exc))
        if "filter" in msg or ("content" in msg and "safety" in msg):
            return ProviderContentFiltered(provider=provider, detail=str(exc))
        if (
            "auth" in msg
            or "unauthorized" in msg
            or "forbidden" in msg
            or "401" in msg
            or "403" in msg
        ):
            return ProviderAuthError(provider=provider, detail=str(exc))
        if "context" in msg and (
            "overflow" in msg or "length" in msg or "token" in msg or "maximum context" in msg
        ):
            return ProviderContextOverflow(provider=provider, detail=str(exc))
        if "not supported" in msg or "unsupported" in msg:
            return ProviderUnsupported(provider=provider, detail=str(exc))
        if (
            "invalid" in msg
            or "bad request" in msg
            or "400" in msg
            or "422" in msg
            or "not found" in msg
        ):
            return ProviderBadRequest(provider=provider, detail=str(exc))
        if "busy" in msg:
            return ProviderBusy(provider=provider, detail=str(exc))
        return GatewayError(message=str(exc), provider=provider)


class CompletionChunk:
    """A single chunk of streaming completion output."""

    def __init__(
        self,
        content: str = "",
        role: str | None = None,
        usage: dict[str, int] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        done: bool = False,
    ) -> None:
        self.content = content
        self.role = role
        self.usage = usage
        self.tool_calls = tool_calls or []
        self.done = done


class ChatCompletionRequest:
    """Request sent to a provider adapter."""

    def __init__(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],  # tool/assistant turns carry tool_calls, not just str
        temperature: float | None = None,
        max_tokens: int | None = None,
        stream: bool = False,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> None:
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.stream = stream
        self.tools = tools
        self.tool_choice = tool_choice
        self.timeout = timeout
        self.extra = kwargs


class ChatCompletionResponse:
    """Non-streaming response from a provider adapter."""

    def __init__(
        self,
        content: str = "",
        model: str = "",
        finish_reason: str = "",
        usage: dict[str, int] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
    ) -> None:
        self.content = content
        self.model = model
        self.finish_reason = finish_reason
        self.usage = usage
        self.tool_calls = tool_calls or []


class BaseProviderAdapter(ABC):
    """Base class for provider adapters."""

    provider_name: str = ""
    # True for deterministic fakes that must never serve production traffic
    # (P13 agent loop fails closed on these in production). Real adapters
    # leave this False; injecting a custom adapter is a trust decision.
    is_test_double: bool = False

    @abstractmethod
    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Send a chat completion request."""
        ...

    def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        """Send a streaming chat completion request."""
        raise NotImplementedError

    @abstractmethod
    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        """Generate embeddings for texts."""
        ...


class TestProviderAdapter(BaseProviderAdapter):
    __test__ = False

    """Deterministic test adapter that returns predictable responses."""

    provider_name = "test"
    is_test_double = True

    def __init__(self, response_text: str = "Test response") -> None:
        self.response_text = response_text

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        return ChatCompletionResponse(
            content=self.response_text,
            model=request.model,
            finish_reason="stop",
            usage={"prompt_tokens": len(request.messages), "completion_tokens": 1},
        )

    async def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        yield CompletionChunk(content=self.response_text, role="assistant")
        yield CompletionChunk(done=True)

    async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]
