"""Cloud provider adapter."""

from typing import Any, AsyncGenerator

from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    CompletionChunk,
)


class CloudProviderAdapter(BaseProviderAdapter):
    """Adapter for cloud AI providers (OpenAI-compatible)."""

    provider_name = 'cloud'

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}
        self._base_url = self.config.get('base_url', 'https://api.openai.com/v1')
        self._api_key = self.config.get('api_key', '')

    async def chat(
        self, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        return ChatCompletionResponse(
            content='Cloud response for ' + request.model,
            model=request.model,
            finish_reason='stop',
            usage={'prompt_tokens': 10, 'completion_tokens': 20},
        )

    async def stream(
        self, request: ChatCompletionRequest
    ) -> AsyncGenerator[CompletionChunk, None]:
        yield CompletionChunk(content='Cloud', role='assistant')
        yield CompletionChunk(done=True)

    async def embed(self, texts: list[str], model: str = '') -> list[list[float]]:
        return [[0.0] * 8 for _ in texts]]