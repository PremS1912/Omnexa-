"""AI Gateway service - adapter management and error mapping."""

import asyncio
from typing import Any

from omnexa.domains.ai_gateway.exceptions import (
    GatewayNotImplemented,
    GatewayRetryExhausted,
    ProviderAuthError,
    ProviderBusy,
    ProviderContentFiltered,
    ProviderRateLimited,
    ProviderTimeout,
)
from omnexa.domains.ai_gateway.protocol import (
    BaseProviderAdapter,
    ChatCompletionRequest,
    ChatCompletionResponse,
    CompletionChunk,
    GatewayErrorMapping,
    TestProviderAdapter,
)
from omnexa.domains.ai_gateway.schemas import GatewayConfig


class GatewayService:
    """Manages provider adapters and routes requests."""

    def __init__(self) -> None:
        self._adapters: dict[str, BaseProviderAdapter] = {}

    def register(self, adapter: BaseProviderAdapter) -> None:
        self._adapters[adapter.provider_name] = adapter

    def get_adapter(self, provider_name: str) -> BaseProviderAdapter:
        adapter = self._adapters.get(provider_name)
        if adapter is None:
            raise GatewayNotImplemented(provider=provider_name)
        return adapter

    async def chat(
        self, provider_name: str, request: ChatCompletionRequest
    ) -> ChatCompletionResponse:
        adapter = self.get_adapter(provider_name)
        try:
            return await adapter.chat(request)
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def stream(
        self, provider_name: str, request: ChatCompletionRequest
    ) -> Any:
        adapter = self.get_adapter(provider_name)
        try:
            async for chunk in adapter.stream(request):
                yield chunk
        except Exception as exc:
            raise GatewayErrorMapping.from_exception(exc, provider_name) from exc

    async def retry_with_backoff(
        self,
        provider_name: str,
        request: ChatCompletionRequest,
        *,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ) -> ChatCompletionResponse:
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return await self.chat(provider_name, request)
            except (ProviderTimeout, ProviderBusy) as exc:
                last_error = exc
                if attempt < max_retries:
                    delay = base_delay * (2 ** attempt)
                    await asyncio.sleep(delay)
        raise GatewayRetryExhausted(
            provider=provider_name, attempts=max_retries
        ) from last_error


def create_gateway_service_from_config(
    configs: list[GatewayConfig],
) -> GatewayService:
    """Create a gateway service from configuration."""
    service = GatewayService()
    for config in configs:
        if config.provider == 'test':
            from omnexa.domains.ai_gateway.protocol import TestProviderAdapter

            adapter = TestProviderAdapter()
            service.register(adapter)
        else:
            from omnexa.domains.ai_gateway.adapters import CloudProviderAdapter

            adapter = CloudProviderAdapter(config.model_config)
            service.register(adapter)
    return service