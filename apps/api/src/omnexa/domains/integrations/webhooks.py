"""Secure webhook verification and asynchronous enqueue."""

import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import stable_hash
from omnexa.domains.integrations.exceptions import (
    ConnectionInactive,
    ProviderError,
    WebhookDuplicate,
    WebhookReplayDetected,
    WebhookSignatureInvalid,
)
from omnexa.domains.integrations.models import IntegrationAuditRecord, IntegrationWebhookEvent
from omnexa.domains.integrations.service import IntegrationService


class WebhookProcessor:
    def __init__(self, service: IntegrationService) -> None:
        self.service = service
        self.repository = service.repository
        self._events: dict[str, deque[float]] = defaultdict(deque)

    async def process(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        *,
        integration_key: str,
        organization_id: UUID,
        connection_id: UUID,
        client_ip: str = "unknown",
    ) -> tuple[str, str]:
        if len(raw_body) > settings.integration_max_request_bytes:
            raise ProviderError(message="Webhook body exceeds the configured limit")
        self._check_flood(f"{organization_id}:{connection_id}:{client_ip}")
        connection = await self.repository.get_connection(organization_id, connection_id)
        if connection.status != "active" or connection.revoked_at is not None:
            raise ConnectionInactive()
        definition = await self.repository.get_definition(integration_key)
        if connection.definition_id != definition.id:
            raise ProviderError(message="Webhook connection does not match integration")
        if definition.key != integration_key or not definition.webhook_support:
            raise ProviderError(message="Webhook support is not enabled")
        credentials = self.service.cipher.decrypt(connection.encrypted_credentials)
        adapter = self.service.registry.get_adapter(integration_key)
        try:
            event_id, normalized = adapter.verify_webhook(raw_body, headers, credentials)
        except ProviderError as exc:
            raise WebhookSignatureInvalid() from exc
        self._check_replay(headers, integration_key)
        existing = await self.repository.get_webhook_event(organization_id, event_id)
        if existing is not None:
            raise WebhookDuplicate()
        event = IntegrationWebhookEvent(
            organization_id=organization_id,
            definition_id=definition.id,
            connection_id=connection_id,
            provider_event_id=event_id,
            event_type=str(normalized.get("type", "unknown")),
            normalized_event=normalized,
            payload_hash=stable_hash(normalized),
            status="received",
            received_at=datetime.now(UTC).replace(tzinfo=None),
        )
        try:
            await self.repository.create_webhook_event(event)
            job = await self.service.enqueue_webhook_job(
                organization_id,
                connection_id,
                integration_key,
                event_id,
                normalized,
            )
        except IntegrityError as exc:
            raise WebhookDuplicate() from exc
        await self.repository.create_audit(
            IntegrationAuditRecord(
                organization_id=organization_id,
                connection_id=connection_id,
                action_key="webhook.enqueue",
                status="ok",
                arguments_hash=stable_hash({"event_id": event_id, "job_id": str(job.id)}),
                result_hash=None,
            )
        )
        return event_id, "queued"

    def _check_flood(self, key: str) -> None:
        now = time.monotonic()
        events = self._events[key]
        while events and now - events[0] >= 60:
            events.popleft()
        if len(events) >= settings.integration_rate_limit_requests:
            raise ProviderError(message="Webhook rate limit exceeded")
        events.append(now)

    @staticmethod
    def _check_replay(headers: dict[str, str], integration_key: str) -> None:
        timestamp = headers.get("x-omnexa-webhook-timestamp")
        if integration_key == "slack":
            timestamp = timestamp or headers.get("x-slack-request-timestamp")
        if integration_key == "github":
            timestamp = timestamp or headers.get("x-github-delivery")
        if not timestamp:
            return
        try:
            value = int(timestamp)
        except ValueError as exc:
            raise WebhookReplayDetected() from exc
        if abs(time.time() - value) > settings.integration_webhook_replay_window_seconds:
            raise WebhookReplayDetected()
