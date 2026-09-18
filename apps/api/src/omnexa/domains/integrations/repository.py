"""Tenant-scoped integration repository."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.integrations.exceptions import (
    ApprovalNotFound,
    ConnectionNotFound,
    IntegrationNotFound,
)
from omnexa.domains.integrations.models import (
    IntegrationActionApproval,
    IntegrationActionIdempotency,
    IntegrationAuditRecord,
    IntegrationConnection,
    IntegrationDefinition,
    IntegrationOAuthState,
    IntegrationWebhookEvent,
)


class IntegrationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_definitions(self) -> list[IntegrationDefinition]:
        result = await self.session.execute(
            select(IntegrationDefinition)
            .where(IntegrationDefinition.is_active.is_(True))
            .order_by(IntegrationDefinition.display_name)
        )
        return list(result.scalars().all())

    async def find_definition(self, key: str) -> IntegrationDefinition | None:
        result = await self.session.execute(
            select(IntegrationDefinition).where(
                IntegrationDefinition.key == key,
                IntegrationDefinition.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def create_definition(
        self,
        definition: IntegrationDefinition,
    ) -> IntegrationDefinition:
        self.session.add(definition)
        await self.session.flush()
        return definition

    async def get_definition(self, key: str) -> IntegrationDefinition:
        result = await self.session.execute(
            select(IntegrationDefinition).where(
                IntegrationDefinition.key == key,
                IntegrationDefinition.is_active.is_(True),
            )
        )
        definition = result.scalar_one_or_none()
        if definition is None:
            raise IntegrationNotFound()
        return definition

    async def create_connection(self, connection: IntegrationConnection) -> IntegrationConnection:
        self.session.add(connection)
        await self.session.flush()
        return connection

    async def get_definition_by_id(self, definition_id: UUID) -> IntegrationDefinition:
        result = await self.session.execute(
            select(IntegrationDefinition).where(IntegrationDefinition.id == definition_id)
        )
        definition = result.scalar_one_or_none()
        if definition is None:
            raise IntegrationNotFound()
        return definition

    async def get_connection(
        self,
        organization_id: UUID,
        connection_id: UUID,
    ) -> IntegrationConnection:
        result = await self.session.execute(
            select(IntegrationConnection).where(
                IntegrationConnection.id == connection_id,
                IntegrationConnection.organization_id == organization_id,
            )
        )
        connection = result.scalar_one_or_none()
        if connection is None:
            raise ConnectionNotFound()
        return connection

    async def get_connection_by_id(self, connection_id: UUID) -> IntegrationConnection | None:
        result = await self.session.execute(
            select(IntegrationConnection).where(IntegrationConnection.id == connection_id)
        )
        return result.scalar_one_or_none()

    async def list_connections(
        self,
        organization_id: UUID,
    ) -> list[IntegrationConnection]:
        result = await self.session.execute(
            select(IntegrationConnection)
            .where(IntegrationConnection.organization_id == organization_id)
            .order_by(IntegrationConnection.created_at.desc())
        )
        return list(result.scalars().all())

    async def revoke_connection(
        self,
        organization_id: UUID,
        connection_id: UUID,
        revoked_at: datetime,
    ) -> IntegrationConnection:
        connection = await self.get_connection(organization_id, connection_id)
        connection.status = 'revoked'
        connection.revoked_at = revoked_at
        await self.session.flush()
        return connection

    async def create_oauth_state(self, state: IntegrationOAuthState) -> IntegrationOAuthState:
        self.session.add(state)
        await self.session.flush()
        return state

    async def get_oauth_state(
        self,
        organization_id: UUID,
        state_hash: str,
    ) -> IntegrationOAuthState | None:
        result = await self.session.execute(
            select(IntegrationOAuthState).where(
                IntegrationOAuthState.organization_id == organization_id,
                IntegrationOAuthState.state_hash == state_hash,
                IntegrationOAuthState.used_at.is_(None),
                IntegrationOAuthState.expires_at > datetime.now(UTC).replace(tzinfo=None),
            )
        )
        return result.scalar_one_or_none()

    async def get_oauth_state_by_hash(self, state_hash: str) -> IntegrationOAuthState | None:
        result = await self.session.execute(
            select(IntegrationOAuthState).where(
                IntegrationOAuthState.state_hash == state_hash,
                IntegrationOAuthState.used_at.is_(None),
                IntegrationOAuthState.expires_at > datetime.now(UTC).replace(tzinfo=None),
            )
        )
        return result.scalar_one_or_none()

    async def consume_oauth_state(self, state: IntegrationOAuthState) -> None:
        state.used_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()

    async def create_approval(
        self, approval: IntegrationActionApproval
    ) -> IntegrationActionApproval:
        self.session.add(approval)
        await self.session.flush()
        return approval

    async def get_approval(
        self,
        organization_id: UUID,
        approval_id: UUID,
    ) -> IntegrationActionApproval:
        result = await self.session.execute(
            select(IntegrationActionApproval).where(
                IntegrationActionApproval.id == approval_id,
                IntegrationActionApproval.organization_id == organization_id,
            )
        )
        approval = result.scalar_one_or_none()
        if approval is None:
            raise ApprovalNotFound()
        return approval

    async def find_approval(
        self,
        organization_id: UUID,
        connection_id: UUID,
        action_key: str,
        arguments_hash: str,
    ) -> IntegrationActionApproval | None:
        result = await self.session.execute(
            select(IntegrationActionApproval)
            .where(
                IntegrationActionApproval.organization_id == organization_id,
                IntegrationActionApproval.connection_id == connection_id,
                IntegrationActionApproval.action_key == action_key,
                IntegrationActionApproval.arguments_hash == arguments_hash,
                IntegrationActionApproval.status == 'approved',
                IntegrationActionApproval.expires_at > datetime.now(UTC).replace(tzinfo=None),
            )
            .order_by(IntegrationActionApproval.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def create_idempotency(
        self,
        record: IntegrationActionIdempotency,
    ) -> IntegrationActionIdempotency:
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_idempotency(
        self,
        organization_id: UUID,
        idempotency_key: str,
    ) -> IntegrationActionIdempotency | None:
        result = await self.session.execute(
            select(IntegrationActionIdempotency).where(
                IntegrationActionIdempotency.organization_id == organization_id,
                IntegrationActionIdempotency.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def update_idempotency(
        self,
        record: IntegrationActionIdempotency,
        *,
        status: str,
        result_hash: str | None = None,
        error_code: str | None = None,
        completed_at: datetime | None = None,
    ) -> IntegrationActionIdempotency:
        record.status = status
        record.result_hash = result_hash
        record.error_code = error_code
        record.completed_at = completed_at
        await self.session.flush()
        return record

    async def create_audit(self, audit: IntegrationAuditRecord) -> IntegrationAuditRecord:
        self.session.add(audit)
        await self.session.flush()
        return audit

    async def list_audit(
        self,
        organization_id: UUID,
        limit: int = 100,
    ) -> list[IntegrationAuditRecord]:
        result = await self.session.execute(
            select(IntegrationAuditRecord)
            .where(IntegrationAuditRecord.organization_id == organization_id)
            .order_by(IntegrationAuditRecord.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create_webhook_event(
        self,
        event: IntegrationWebhookEvent,
    ) -> IntegrationWebhookEvent:
        self.session.add(event)
        await self.session.flush()
        return event

    async def get_webhook_event(
        self,
        organization_id: UUID,
        provider_event_id: str,
    ) -> IntegrationWebhookEvent | None:
        result = await self.session.execute(
            select(IntegrationWebhookEvent).where(
                IntegrationWebhookEvent.organization_id == organization_id,
                IntegrationWebhookEvent.provider_event_id == provider_event_id,
            )
        )
        return result.scalar_one_or_none()

    async def mark_webhook_processed(self, event: IntegrationWebhookEvent) -> None:
        event.status = 'processed'
        event.processed_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()
