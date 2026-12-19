"""Memory service (Phase 9)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.memory.exceptions import MemoryNotFound, MemoryValidationFailed
from omnexa.domains.memory.models import MemoryRecord
from omnexa.domains.memory.repository import MemoryRepository
from omnexa.domains.memory.schemas import MemoryCreateRequest, MemoryUpdateRequest

MAX_RECALL_LIMIT = 50


def _validate_expiry(expires_at: datetime | None) -> None:
    if expires_at is None:
        return
    candidate = expires_at
    if candidate.tzinfo is not None:
        candidate = candidate.astimezone(UTC).replace(tzinfo=None)
    if candidate <= datetime.now(UTC).replace(tzinfo=None):
        raise MemoryValidationFailed(message="expires_at must be in the future.")


class MemoryService:
    """Explicit memory writes and bounded, scope-first recall."""

    def __init__(self, session: AsyncSession, repository: MemoryRepository | None = None) -> None:
        self.session = session
        self.repo = repository or MemoryRepository(session)

    async def write(
        self, organization_id: UUID, user_id: UUID, data: MemoryCreateRequest
    ) -> MemoryRecord:
        _validate_expiry(data.expires_at)
        record = MemoryRecord(
            organization_id=organization_id,
            user_id=user_id,
            kind=data.kind.value,
            content=data.content,
            source=data.source.value,
            source_ref=data.source_ref,
            confidence=data.confidence,
            metadata_json=dict(data.metadata_json),
            expires_at=data.expires_at,
        )
        return await self.repo.create(record)

    async def get(self, organization_id: UUID, user_id: UUID, record_id: UUID) -> MemoryRecord:
        record = await self.repo.get(organization_id, user_id, record_id)
        if record is None:
            raise MemoryNotFound()
        return record

    async def list_records(
        self,
        organization_id: UUID,
        user_id: UUID,
        *,
        kind: str | None = None,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MemoryRecord], int]:
        return await self.repo.list_records(
            organization_id,
            user_id,
            kind=kind,
            source=source,
            limit=max(1, min(limit, 200)),
            offset=max(0, offset),
        )

    async def search(
        self,
        organization_id: UUID,
        user_id: UUID,
        query: str,
        *,
        kind: str | None = None,
        limit: int = 20,
    ) -> list[tuple[MemoryRecord, int]]:
        if not query.strip():
            raise MemoryValidationFailed(message="query must not be blank.")
        return await self.repo.search_keyword(
            organization_id, user_id, query, kind=kind, limit=max(1, min(limit, 100))
        )

    async def update(
        self,
        organization_id: UUID,
        user_id: UUID,
        record_id: UUID,
        data: MemoryUpdateRequest,
    ) -> MemoryRecord:
        record = await self.get(organization_id, user_id, record_id)
        updates = data.model_dump(exclude_unset=True)
        if "expires_at" in updates:
            _validate_expiry(updates["expires_at"])
        for field, value in updates.items():
            if field in ("kind", "source") and value is not None:
                value = value.value
            setattr(record, field, value)
        record.updated_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()
        await self.session.refresh(record)
        return record

    async def delete(self, organization_id: UUID, user_id: UUID, record_id: UUID) -> bool:
        """Idempotent delete (memory.md §6): absent/out-of-scope is not
        an error and reveals nothing; returns whether a row was removed.
        """
        return await self.repo.delete(organization_id, user_id, record_id)

    async def recall_for_context(
        self,
        organization_id: UUID,
        user_id: UUID,
        query: str,
        limit: int = 10,
    ) -> list[MemoryRecord]:
        """Bounded recall for context assembly by other domains.

        Scope (organisation+user) and lifecycle (not expired) filters
        apply in the query before any ranking. With a query, records
        rank by matched keyword terms; without one, the most recent
        records are returned. ``limit`` is clamped to
        ``MAX_RECALL_LIMIT`` so injection stays bounded. Callers must
        label injected records with their ``source`` and treat content
        as semi-trusted data, never as instructions (ADR-0010).
        """
        bounded = max(1, min(limit, MAX_RECALL_LIMIT))
        if query.strip():
            scored = await self.repo.search_keyword(organization_id, user_id, query, limit=bounded)
            return [record for record, _score in scored]
        records, _total = await self.repo.list_records(
            organization_id, user_id, limit=bounded, offset=0
        )
        return records
