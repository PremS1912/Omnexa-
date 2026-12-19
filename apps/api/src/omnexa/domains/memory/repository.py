"""Memory repository (Phase 9).

Every query filters organisation AND user first, then lifecycle
(not expired), then relevance — never the other way round
(docs/architecture/memory.md §4).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from omnexa.domains.memory.models import MemoryRecord

MAX_SEARCH_TERMS = 16


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def tokenize_query(query: str) -> list[str]:
    """Split a keyword query into distinct lowercase terms (bounded)."""
    terms: list[str] = []
    for term in re.findall(r"[\w][\w\-']*", query.lower()):
        if term not in terms:
            terms.append(term)
        if len(terms) >= MAX_SEARCH_TERMS:
            break
    return terms


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class MemoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _scoped(self, organization_id: UUID, user_id: UUID) -> list[ColumnElement[bool]]:
        now = _now()
        return [
            MemoryRecord.organization_id == organization_id,
            MemoryRecord.user_id == user_id,
            or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now),
        ]

    async def create(self, record: MemoryRecord) -> MemoryRecord:
        self.session.add(record)
        await self.session.flush()
        await self.session.refresh(record)
        return record

    async def get(
        self, organization_id: UUID, user_id: UUID, record_id: UUID
    ) -> MemoryRecord | None:
        result = await self.session.execute(
            select(MemoryRecord).where(
                *self._scoped(organization_id, user_id),
                MemoryRecord.id == record_id,
            )
        )
        return result.scalar_one_or_none()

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
        conditions = self._scoped(organization_id, user_id)
        if kind is not None:
            conditions.append(MemoryRecord.kind == kind)
        if source is not None:
            conditions.append(MemoryRecord.source == source)
        total = (
            await self.session.execute(
                select(func.count()).select_from(MemoryRecord).where(*conditions)
            )
        ).scalar_one()
        result = await self.session.execute(
            select(MemoryRecord)
            .where(*conditions)
            .order_by(MemoryRecord.created_at.desc(), MemoryRecord.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def search_keyword(
        self,
        organization_id: UUID,
        user_id: UUID,
        query: str,
        *,
        kind: str | None = None,
        limit: int = 20,
    ) -> list[tuple[MemoryRecord, int]]:
        """Keyword search ranked by matched-term count, then recency.

        Terms match case-insensitively as substrings of ``content``
        (LIKE wildcards in the query are escaped, so ``%``/``_`` in user
        input never widen the match). This is keyword retrieval only —
        no embeddings are stored or faked.
        """
        terms = tokenize_query(query)
        if not terms:
            return []
        conditions = self._scoped(organization_id, user_id)
        if kind is not None:
            conditions.append(MemoryRecord.kind == kind)
        matchers = [
            MemoryRecord.content.ilike(f"%{_escape_like(term)}%", escape="\\") for term in terms
        ]
        score: ColumnElement[int] = case((matchers[0], 1), else_=0)
        for matcher in matchers[1:]:
            score = score + case((matcher, 1), else_=0)
        result = await self.session.execute(
            select(MemoryRecord, score.label("matched_terms"))
            .where(*conditions, or_(*matchers))
            .order_by(
                score.desc(),
                MemoryRecord.confidence.desc(),
                MemoryRecord.created_at.desc(),
                MemoryRecord.id.desc(),
            )
            .limit(limit)
        )
        return [(row[0], int(row[1])) for row in result.all()]

    async def delete(self, organization_id: UUID, user_id: UUID, record_id: UUID) -> bool:
        """Hard-delete within scope. Returns True when a row was removed.

        Expired records are deletable too (deletion must be complete),
        so this path does not apply the expiry filter.
        """
        result = await self.session.execute(
            select(MemoryRecord).where(
                MemoryRecord.organization_id == organization_id,
                MemoryRecord.user_id == user_id,
                MemoryRecord.id == record_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return False
        await self.session.delete(record)
        await self.session.flush()
        return True
