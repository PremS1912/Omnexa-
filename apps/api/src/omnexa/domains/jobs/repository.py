"""Jobs domain repository."""

from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Column, DateTime, Integer, String, func, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.base import Base
from omnexa.domains.jobs.schemas import JobStatus


class JobModel(Base):
    __tablename__ = 'jobs'

    id = Column(PGUUID(as_uuid=True), primary_key=True)
    organization_id = Column(PGUUID(as_uuid=True), nullable=False, index=True)
    type = Column(String(), nullable=False)
    status = Column(String(), nullable=False)
    payload = Column(JSON(), nullable=True)
    result = Column(JSON(), nullable=True)
    error = Column(JSON(), nullable=True)
    progress = Column(Integer(), nullable=True)
    idempotency_key = Column(String(), nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class JobsRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, job_data: dict[str, Any]) -> JobModel:
        job = JobModel(**job_data)
        self.session.add(job)
        await self.session.flush()
        return job

    async def get_by_id(self, organization_id: UUID, job_id: UUID) -> JobModel | None:
        result = await self.session.execute(
            select(JobModel).where(
                JobModel.id == job_id,
                JobModel.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        organization_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 20,
        status: JobStatus | None = None,
        type: str | None = None,
    ) -> list[JobModel]:
        query = (
            select(JobModel)
            .where(JobModel.organization_id == organization_id)
            .order_by(JobModel.created_at.desc())
        )

        if status:
            query = query.where(JobModel.status == status.value)
        if type:
            query = query.where(JobModel.type == type)

        if cursor:
            try:
                cursor_id = UUID(cursor)
                query = query.where(JobModel.id < cursor_id)
            except ValueError:
                pass

        query = query.limit(limit + 1)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def count(self, organization_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count(JobModel.id)).where(JobModel.organization_id == organization_id)
        )
        return result.scalar_one()
