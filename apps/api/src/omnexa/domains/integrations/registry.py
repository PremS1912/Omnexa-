"""Generic integration definitions and provider registration."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from omnexa.domains.integrations.schemas import AuthenticationType, RiskClass


@dataclass(frozen=True)
class ActionDefinition:
    key: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    risk_class: RiskClass
    idempotent: bool = False
    requires_approval: bool = False
    timeout_seconds: float = 10.0
    max_request_bytes: int = 1024 * 1024
    max_response_bytes: int = 1024 * 1024


@dataclass(frozen=True)
class IntegrationDefinition:
    key: str
    display_name: str
    authentication_type: AuthenticationType
    scopes: tuple[str, ...]
    capabilities: dict[str, RiskClass]
    rate_limits: dict[str, int]
    webhook_support: bool
    documentation_url: str
    actions: dict[str, ActionDefinition] = field(default_factory=dict)


class ProviderAdapter(Protocol):
    key: str

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        *,
        pkce: bool = False,
        code_challenge: str | None = None,
    ) -> str: ...

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
        *,
        state: str | None = None,
        pkce_verifier: str | None = None,
    ) -> dict[str, Any]: ...

    async def refresh(self, credentials: dict[str, Any]) -> dict[str, Any]: ...

    async def execute(
        self,
        connection_id: str,
        action_key: str,
        arguments: dict[str, Any],
        credentials: dict[str, Any],
    ) -> dict[str, Any]: ...

    def verify_webhook(
        self, raw_body: bytes, headers: dict[str, str], credentials: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]: ...


ActionHandler = Callable[
    [str, dict[str, Any], dict[str, Any]],
    Awaitable[dict[str, Any]],
]


class IntegrationRegistry:
    def __init__(self) -> None:
        self._definitions: dict[str, IntegrationDefinition] = {}
        self._adapters: dict[str, ProviderAdapter] = {}

    def register(
        self,
        definition: IntegrationDefinition,
        adapter: ProviderAdapter,
    ) -> None:
        if definition.key != adapter.key:
            raise ValueError('Provider key must match integration definition')
        if definition.key in self._definitions:
            raise ValueError(f'Integration already registered: {definition.key}')
        self._definitions[definition.key] = definition
        self._adapters[definition.key] = adapter

    def get_definition(self, key: str) -> IntegrationDefinition:
        try:
            return self._definitions[key]
        except KeyError as exc:
            raise KeyError(f'Unknown integration: {key}') from exc

    def get_adapter(self, key: str) -> ProviderAdapter:
        try:
            return self._adapters[key]
        except KeyError as exc:
            raise KeyError(f'Unknown integration provider: {key}') from exc

    def list_definitions(self) -> list[IntegrationDefinition]:
        return list(self._definitions.values())

    def get_action(self, integration_key: str, action_key: str) -> ActionDefinition:
        definition = self.get_definition(integration_key)
        try:
            return definition.actions[action_key]
        except KeyError as exc:
            raise KeyError(f'Unknown action: {integration_key}.{action_key}') from exc


registry = IntegrationRegistry()


def get_registry() -> IntegrationRegistry:
    return registry
