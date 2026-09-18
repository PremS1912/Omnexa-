"""Integration lifecycle, approval, execution, and audit service."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jsonschema
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.integrations.credentials import CredentialCipher, stable_hash
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ApprovalExpired,
    ApprovalRequired,
    ConnectionInactive,
    IdempotencyConflict,
    IntegrationNotFound,
    WebhookEventNotFound,
)
from omnexa.domains.integrations.executor import IntegrationExecutor
from omnexa.domains.integrations.models import (
    IntegrationActionApproval,
    IntegrationActionIdempotency,
    IntegrationAuditRecord,
    IntegrationConnection,
    IntegrationDefinition,
    IntegrationOAuthState,
)
from omnexa.domains.integrations.registry import IntegrationRegistry, get_registry
from omnexa.domains.integrations.repository import IntegrationRepository
from omnexa.domains.jobs.schemas import JobCreate, JobResponse
from omnexa.domains.jobs.service import JobsService


class IntegrationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: IntegrationRegistry | None = None,
        cipher: CredentialCipher | None = None,
        executor: IntegrationExecutor | None = None,
        jobs_service: JobsService | None = None,
    ) -> None:
        self.session = session
        self.repository = IntegrationRepository(session)
        self.registry = registry or get_registry()
        self.cipher = cipher or CredentialCipher()
        self.executor = executor or IntegrationExecutor(self.registry)
        self.jobs_service = jobs_service or JobsService(session)

    async def ensure_definitions(self) -> None:
        for registered in self.registry.list_definitions():
            if await self.repository.find_definition(registered.key) is not None:
                continue
            definition = IntegrationDefinition(
                key=registered.key,
                display_name=registered.display_name,
                authentication_type=registered.authentication_type.value,
                scopes=list(registered.scopes),
                capabilities={key: risk.value for key, risk in registered.capabilities.items()},
                rate_limits=dict(registered.rate_limits),
                webhook_support=registered.webhook_support,
                documentation_url=registered.documentation_url,
            )
            try:
                await self.repository.create_definition(definition)
            except IntegrityError:
                await self.session.rollback()

    async def list_definitions(self) -> list[IntegrationDefinition]:
        await self.ensure_definitions()
        return await self.repository.list_definitions()

    async def create_connection(
        self,
        organization_id: UUID,
        integration_key: str,
        name: str,
    ) -> IntegrationConnection:
        await self.ensure_definitions()
        definition = await self.repository.get_definition(integration_key)
        connection = IntegrationConnection(
            organization_id=organization_id,
            definition_id=definition.id,
            name=name,
            status='pending',
            encrypted_credentials={},
            credential_key_version=self.cipher.version,
            scopes=list(definition.scopes),
        )
        return await self.repository.create_connection(connection)

    async def start_oauth(
        self,
        organization_id: UUID,
        integration_key: str,
        name: str,
        redirect_uri: str | None,
    ) -> tuple[IntegrationConnection, str]:
        await self.ensure_definitions()
        definition = await self.repository.get_definition(integration_key)
        adapter = self.registry.get_adapter(integration_key)
        callback_uri = redirect_uri or self._default_redirect_uri(integration_key)
        if not callback_uri:
            raise IntegrationNotFound()
        state = uuid4().hex
        connection = await self.create_connection(organization_id, integration_key, name)
        state_record = IntegrationOAuthState(
            organization_id=organization_id,
            connection_id=connection.id,
            definition_id=definition.id,
            state_hash=stable_hash(state),
            redirect_uri=callback_uri,
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=10),
        )
        await self.repository.create_oauth_state(state_record)
        return connection, adapter.authorization_url(state, callback_uri)

    async def complete_oauth(
        self,
        organization_id: UUID,
        state: str,
        code: str,
    ) -> IntegrationConnection:
        state_hash = stable_hash(state)
        state_record = await self.repository.get_oauth_state(organization_id, state_hash)
        if state_record is None:
            raise IntegrationNotFound()
        definition = await self.repository.get_definition_by_id(state_record.definition_id)
        adapter = self.registry.get_adapter(definition.key)
        credentials = await adapter.exchange_code(code, state_record.redirect_uri)
        connection = await self.repository.get_connection(
            organization_id, state_record.connection_id
        )
        connection.encrypted_credentials = self.cipher.encrypt(credentials)
        connection.status = 'active'
        connection.provider_account_id = self._provider_account_id(credentials)
        connection.scopes = list(credentials.get('scope', connection.scopes))
        connection.expires_at = self._credential_expiry(credentials)
        await self.repository.consume_oauth_state(state_record)
        await self._audit(
            organization_id,
            connection,
            'connection.authorize',
            'ok',
            None,
            None,
        )
        return connection

    async def complete_oauth_from_state(
        self,
        state: str,
        code: str,
    ) -> IntegrationConnection:
        state_record = await self.repository.get_oauth_state_by_hash(stable_hash(state))
        if state_record is None:
            raise IntegrationNotFound()
        return await self.complete_oauth(state_record.organization_id, state, code)

    async def revoke_connection(
        self,
        organization_id: UUID,
        connection_id: UUID,
    ) -> IntegrationConnection:
        connection = await self.repository.revoke_connection(
            organization_id,
            connection_id,
            datetime.now(UTC).replace(tzinfo=None),
        )
        await self._audit(
            organization_id,
            connection,
            'connection.revoke',
            'ok',
            None,
            None,
        )
        return connection

    async def create_approval(
        self,
        organization_id: UUID,
        connection_id: UUID,
        action_key: str,
        arguments: dict[str, Any],
        expires_in_seconds: int = 300,
    ) -> IntegrationActionApproval:
        connection = await self.repository.get_connection(organization_id, connection_id)
        self._require_active(connection)
        integration_key = await self._integration_key_for_connection(connection)
        action = self.registry.get_action(integration_key, action_key)
        if not action.requires_approval:
            raise ApprovalRequired()
        now = datetime.now(UTC).replace(tzinfo=None)
        approval = IntegrationActionApproval(
            organization_id=organization_id,
            connection_id=connection_id,
            action_key=action_key,
            arguments_hash=stable_hash(arguments),
            status='pending',
            expires_at=now + timedelta(seconds=expires_in_seconds),
        )
        return await self.repository.create_approval(approval)

    async def decide_approval(
        self,
        organization_id: UUID,
        approval_id: UUID,
        approved: bool,
        actor_user_id: UUID | None,
    ) -> IntegrationActionApproval:
        approval = await self.repository.get_approval(organization_id, approval_id)
        if approval.status != 'pending':
            raise ApprovalExpired()
        approval.status = 'approved' if approved else 'rejected'
        approval.approved_by = actor_user_id if approved else None
        approval.approved_at = datetime.now(UTC).replace(tzinfo=None) if approved else None
        await self._audit(
            organization_id,
            None,
            f'approval.{approval.status}',
            approval.status,
            approval.arguments_hash,
            None,
            connection_id=approval.connection_id,
        )
        return approval

    async def execute(
        self,
        organization_id: UUID,
        connection_id: UUID,
        action_key: str,
        arguments: dict[str, Any],
        *,
        actor_user_id: UUID | None = None,
        approval_id: UUID | None = None,
        idempotency_key: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any]:
        connection = await self.repository.get_connection(organization_id, connection_id)
        self._require_active(connection)
        integration_key = await self._integration_key_for_connection(connection)
        action = self.registry.get_action(integration_key, action_key)
        self._validate_input(action, arguments)
        if action.requires_approval:
            approval = None
            if approval_id is not None:
                approval = await self.repository.get_approval(organization_id, approval_id)
            else:
                approval = await self.repository.find_approval(
                    organization_id,
                    connection_id,
                    action_key,
                    stable_hash(arguments),
                )
            if approval is None or approval.connection_id != connection_id:
                raise ApprovalRequired()
            if approval.organization_id != organization_id:
                raise ApprovalExpired()
            if approval.status != 'approved' or approval.expires_at <= datetime.now(UTC).replace(
                tzinfo=None
            ):
                raise ApprovalExpired()

        arguments_hash = stable_hash(arguments)
        idempotency_record: IntegrationActionIdempotency | None = None
        if idempotency_key:
            existing = await self.repository.get_idempotency(organization_id, idempotency_key)
            if existing is not None:
                self._validate_idempotency_record(
                    existing,
                    connection_id,
                    action_key,
                    arguments_hash,
                )
                if existing.status == 'failed':
                    raise IdempotencyConflict()
                return {'status': 'duplicate', 'result': {'idempotency_key': idempotency_key}}
            idempotency_record = IntegrationActionIdempotency(
                organization_id=organization_id,
                idempotency_key=idempotency_key,
                connection_id=connection_id,
                action_key=action_key,
                arguments_hash=arguments_hash,
                status='processing',
            )
            try:
                await self.repository.create_idempotency(idempotency_record)
            except IntegrityError as exc:
                await self.session.rollback()
                existing = await self.repository.get_idempotency(
                    organization_id,
                    idempotency_key,
                )
                if existing is None:
                    raise
                self._validate_idempotency_record(
                    existing,
                    connection_id,
                    action_key,
                    arguments_hash,
                )
                if existing.status == 'failed':
                    raise IdempotencyConflict() from exc
                return {'status': 'duplicate', 'result': {'idempotency_key': idempotency_key}}

        try:
            credentials = self.cipher.decrypt(connection.encrypted_credentials)
            if self._credentials_need_refresh(credentials):
                credentials = await self.registry.get_adapter(integration_key).refresh(credentials)
                connection.encrypted_credentials = self.cipher.encrypt(credentials)
            result = await self.executor.execute(
                integration_key,
                str(connection_id),
                action_key,
                arguments,
                credentials,
                cancel_event=cancel_event,
            )
        except Exception as exc:
            if idempotency_record is not None:
                await self.repository.update_idempotency(
                    idempotency_record,
                    status='failed',
                    error_code=getattr(exc, 'code', 'integration.provider_error'),
                    completed_at=datetime.now(UTC).replace(tzinfo=None),
                )
            await self._audit(
                organization_id,
                connection,
                action_key,
                'failed',
                arguments_hash,
                None,
                error_code=getattr(exc, 'code', 'integration.provider_error'),
                actor_user_id=actor_user_id,
            )
            raise

        if idempotency_record is not None:
            await self.repository.update_idempotency(
                idempotency_record,
                status='completed',
                result_hash=stable_hash(result),
                completed_at=datetime.now(UTC).replace(tzinfo=None),
            )
        await self._audit(
            organization_id,
            connection,
            action_key,
            'ok',
            arguments_hash,
            stable_hash(result),
            actor_user_id=actor_user_id,
        )
        return {'status': 'ok', 'result': result}

    async def process_webhook_event(
        self,
        organization_id: UUID,
        provider_event_id: str,
    ) -> dict[str, Any]:
        event = await self.repository.get_webhook_event(organization_id, provider_event_id)
        if event is None:
            raise WebhookEventNotFound()
        if event.status == 'processed':
            return {'status': 'duplicate', 'event_id': provider_event_id}
        connection = await self.repository.get_connection(organization_id, event.connection_id)
        definition = await self.repository.get_definition_by_id(event.definition_id)
        if connection.definition_id != definition.id:
            raise WebhookEventNotFound()
        await self.repository.mark_webhook_processed(event)
        await self._audit(
            organization_id,
            connection,
            'webhook.process',
            'ok',
            event.payload_hash,
            None,
        )
        return {'status': 'processed', 'event_id': provider_event_id}

    async def enqueue_webhook_job(
        self,
        organization_id: UUID,
        connection_id: UUID,
        integration_key: str,
        event_id: str,
        normalized_event: dict[str, Any],
    ) -> JobResponse:
        return await self.jobs_service.create_job(
            organization_id,
            JobCreate(
                type='integration.webhook',
                payload={
                    'connection_id': str(connection_id),
                    'integration_key': integration_key,
                    'event_id': event_id,
                    'normalized_event': normalized_event,
                },
                idempotency_key=f'webhook:{integration_key}:{event_id}',
            ),
        )

    async def list_audit(
        self,
        organization_id: UUID,
        limit: int = 100,
    ) -> list[IntegrationAuditRecord]:
        return await self.repository.list_audit(organization_id, limit)

    def _default_redirect_uri(self, integration_key: str) -> str:
        if integration_key == 'github':
            return settings.github_redirect_uri
        if integration_key == 'slack':
            return settings.slack_redirect_uri
        return ''

    async def _integration_key_for_connection(self, connection: IntegrationConnection) -> str:
        definition = await self.repository.get_definition_by_id(connection.definition_id)
        return definition.key

    @staticmethod
    def _validate_idempotency_record(
        record: IntegrationActionIdempotency,
        connection_id: UUID,
        action_key: str,
        arguments_hash: str,
    ) -> None:
        if (
            record.connection_id != connection_id
            or record.action_key != action_key
            or record.arguments_hash != arguments_hash
        ):
            raise IdempotencyConflict()

    @staticmethod
    def _require_active(connection: IntegrationConnection) -> None:
        if connection.status != 'active' or connection.revoked_at is not None:
            raise ConnectionInactive()

    @staticmethod
    def _validate_input(action: Any, arguments: dict[str, Any]) -> None:
        try:
            jsonschema.validate(arguments, action.input_schema)
        except jsonschema.ValidationError as exc:
            raise ActionValidationFailed(message=exc.message) from exc

    @staticmethod
    def _credentials_need_refresh(credentials: dict[str, Any]) -> bool:
        expires_at = credentials.get('expires_at')
        if not expires_at:
            return False
        try:
            expiry = datetime.fromisoformat(str(expires_at).replace('Z', '+00:00'))
        except ValueError:
            return False
        return expiry <= datetime.now(UTC) + timedelta(minutes=5)

    @staticmethod
    def _provider_account_id(credentials: dict[str, Any]) -> str | None:
        value = (
            credentials.get('account_id')
            or credentials.get('user_id')
            or credentials.get('team_id')
        )
        return str(value) if value else None

    @staticmethod
    def _credential_expiry(credentials: dict[str, Any]) -> datetime | None:
        value = credentials.get('expires_at') or credentials.get('expires_in')
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return datetime.now(UTC) + timedelta(seconds=float(value))
        try:
            return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except ValueError:
            return None

    async def _audit(
        self,
        organization_id: UUID,
        connection: IntegrationConnection | None,
        action_key: str,
        status: str,
        arguments_hash: str | None,
        result_hash: str | None,
        *,
        error_code: str | None = None,
        actor_user_id: UUID | None = None,
        connection_id: UUID | None = None,
    ) -> None:
        await self.repository.create_audit(
            IntegrationAuditRecord(
                organization_id=organization_id,
                connection_id=connection_id or (connection.id if connection else None),
                actor_user_id=actor_user_id,
                action_key=action_key,
                status=status,
                arguments_hash=arguments_hash,
                result_hash=result_hash,
                error_code=error_code,
            )
        )
