"""Files repository — tenant isolation at the query layer (ADR-0004)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.files.models import StoredFile


class FilesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, record: StoredFile) -> StoredFile:
        self.session.add(record)
        await self.session.flush()
        return record

    async def get(self, organization_id: UUID, file_id: UUID) -> StoredFile | None:
        result = await self.session.execute(
            select(StoredFile).where(
                StoredFile.id == file_id,
                StoredFile.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list(
        self, organization_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[StoredFile]:
        result = await self.session.execute(
            select(StoredFile)
            .where(StoredFile.organization_id == organization_id)
            .order_by(StoredFile.created_at.desc(), StoredFile.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def delete(self, record: StoredFile) -> None:
        await self.session.delete(record)
        await self.session.flush()
