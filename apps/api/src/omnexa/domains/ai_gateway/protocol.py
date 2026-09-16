"""AI Gateway domain - provider abstraction."""

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any


class GatewayError(Exception):
    """Base gateway error."""

    code = 'gateway.error'
    provider: str = ''

    def __init__(self, message: str = '', **context: Any) -> None:
        self.context = context
        super().__init__(message or self.__class__.__name__)


class ProviderTimeout(GatewayError):
    code = 'gateway.provider_timeout'
    message = 'Provider request timed out.'


class ProviderRateLimited(GatewayError):
    code = 'gateway.provider_rate_limited'
    message = 'Provider rate limited.'


class ProviderContentFiltered(GatewayError):
    code = 'gateway.provider_content_filtered'
    message = 'Provider filtered content.'


class ProviderAuthError(GatewayError):
    code = 'gateway.provider_auth_error'
    message = 'Provider authentication failed.'


class ProviderBusy(GatewayError):
    code = 'gateway.provider_busy'
    message = 'Provider is busy.'


class GatewayErrorMapping:
    """Maps provider-specific errors to typed GatewayErrors."""

    @staticmethod
    def from_exception(exc: Exception, provider: str) -> GatewayError:
        msg = str(exc).lower()
        if 'timeout' in msg or 'timed out' in msg:
            return ProviderTimeout(provider=provider)
        if 'rate' in msg or 'limit' in msg or '429' in msg:
            return ProviderRateLimited(provider=provider)
        if 'filter' in msg or 'content' in msg and 'safety' in msg:
            return ProviderContentFiltered(provider=provider)
        if 'auth' in msg or 'unauthorized' in msg or 'forbidden' in msg:
            return ProviderAuthError(provider=provider)
        if 'busy' in msg or 'unavailable' in msg or '503' in msg:
            return ProviderBusy(provider=provider)
        return GatewayError(provider=provider)


class CompletionChunk:
    """A single chunk of streaming completion output."""

    def __init__(
        self,
        content: str = '',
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
        messages: list[dict[str, str]],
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
        content: str = '',
        model: str = '',
        finish_reason: str = '',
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

    provider_name: str = ''

    @abstractmethod
    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Send a chat completion request."""
        ...

    def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        """Send a streaming chat completion request."""
        raise NotImplementedError

    @abstractmethod
    async def embed(self, texts: list[str], model: str = '') -> list[list[float]]:
        """Generate embeddings for texts."""
        ...


class TestProviderAdapter(BaseProviderAdapter):
    """Deterministic test adapter that returns predictable responses."""

    provider_name = 'test'

    def __init__(self, response_text: str = 'Test response') -> None:
        self.response_text = response_text

    async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        return ChatCompletionResponse(
            content=self.response_text,
            model=request.model,
            finish_reason='stop',
            usage={'prompt_tokens': len(request.messages), 'completion_tokens': 1},
        )

    async def stream(self, request: ChatCompletionRequest) -> AsyncGenerator[CompletionChunk, None]:
        yield CompletionChunk(content=self.response_text, role='assistant')
        yield CompletionChunk(done=True)

    async def embed(self, texts: list[str], model: str = '') -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]
