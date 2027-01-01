"""Jobs domain repository."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    and_,
    func,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB as PGJSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.db.base import Base
from omnexa.domains.jobs.schemas import JobStatus


class JobModel(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    organization_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(String(), nullable=False)
    status: Mapped[str] = mapped_column(String(), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(PGJSONB(), nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(PGJSONB(), nullable=True)
    error: Mapped[dict[str, Any] | None] = mapped_column(PGJSONB(), nullable=True)
    progress: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(), nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer(), nullable=False, default=3)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    last_error: Mapped[dict[str, Any] | None] = mapped_column(PGJSONB(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_jobs_organization_idempotency_key",
        ),
    )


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

    async def get_by_id_for_update(
        self,
        organization_id: UUID,
        job_id: UUID,
    ) -> JobModel | None:
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.organization_id == organization_id,
            )
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self,
        organization_id: UUID,
        idempotency_key: str,
    ) -> JobModel | None:
        result = await self.session.execute(
            select(JobModel).where(
                JobModel.organization_id == organization_id,
                JobModel.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_claim(self, job_id: UUID, claim_token: str) -> JobModel | None:
        now = datetime.now(UTC).replace(tzinfo=None)
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.claim_token == claim_token,
                JobModel.status == "running",
                JobModel.cancel_requested.is_(False),
                JobModel.lease_until > now,
            )
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def renew_lease(
        self,
        job_id: UUID,
        claim_token: str,
        lease_seconds: int,
        *,
        now: datetime | None = None,
    ) -> bool:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.claim_token == claim_token,
                JobModel.status == "running",
                JobModel.cancel_requested.is_(False),
                JobModel.lease_until >= now,
            )
            .with_for_update()
        )
        job = result.scalar_one_or_none()
        if job is None:
            return False
        job.lease_until = now + timedelta(seconds=lease_seconds)
        job.updated_at = now
        await self.session.flush()
        return True

    async def cancel_claimed(
        self,
        job_id: UUID,
        claim_token: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.claim_token == claim_token,
                JobModel.status == "running",
            )
            .with_for_update()
        )
        job = result.scalar_one_or_none()
        if job is None:
            return False
        job.status = "cancelled"
        job.cancel_requested = True
        job.completed_at = now
        job.claim_token = None
        job.claimed_at = None
        job.lease_until = None
        job.updated_at = now
        await self.session.flush()
        return True

    async def requeue_claimed(
        self,
        job_id: UUID,
        claim_token: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.claim_token == claim_token,
                JobModel.status == "running",
                JobModel.cancel_requested.is_(False),
            )
            .with_for_update()
        )
        job = result.scalar_one_or_none()
        if job is None:
            return False
        job.status = "queued"
        job.claim_token = None
        job.claimed_at = None
        job.lease_until = None
        job.available_at = now
        job.updated_at = now
        await self.session.flush()
        return True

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
            .order_by(JobModel.created_at.desc(), JobModel.id.desc())
        )

        if status:
            query = query.where(JobModel.status == status.value)
        if type:
            query = query.where(JobModel.type == type)

        if cursor:
            # Keyset cursor "<created_at iso>|<id>" matching the ORDER BY.
            # (The old id-only cursor skipped/repeated rows: UUID order
            # has nothing to do with created_at order.)
            try:
                ts_raw, id_raw = cursor.rsplit("|", 1)
                cursor_ts = datetime.fromisoformat(ts_raw.replace(" ", "T"))
                if cursor_ts.tzinfo is None:
                    cursor_ts = cursor_ts.replace(tzinfo=UTC)
                else:
                    cursor_ts = cursor_ts.astimezone(UTC)
                cursor_id = UUID(id_raw)
                query = query.where(
                    or_(
                        JobModel.created_at < cursor_ts,
                        and_(
                            JobModel.created_at == cursor_ts,
                            JobModel.id < cursor_id,
                        ),
                    )
                )
            except ValueError:
                pass

        query = query.limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def count(self, organization_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count(JobModel.id)).where(JobModel.organization_id == organization_id)
        )
        return result.scalar_one()

    async def claim_next(
        self,
        worker_id: str,
        *,
        lease_seconds: int = 30,
        now: datetime | None = None,
    ) -> JobModel | None:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        query = (
            select(JobModel)
            .where(
                or_(
                    JobModel.status == "queued",
                    (JobModel.status == "running")
                    & or_(JobModel.lease_until < now, JobModel.lease_until.is_(None)),
                ),
                JobModel.cancel_requested.is_(False),
                JobModel.available_at <= now,
            )
            .order_by(JobModel.created_at, JobModel.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        result = await self.session.execute(query)
        job = result.scalar_one_or_none()
        if job is None:
            return None
        job.status = "running"
        job.claim_token = str(uuid4())
        job.claimed_at = now
        job.lease_until = now + timedelta(seconds=lease_seconds)
        job.attempts = (job.attempts or 0) + 1
        job.updated_at = now
        await self.session.flush()
        return job

    async def complete(
        self,
        job: JobModel,
        result: dict[str, Any],
        *,
        now: datetime | None = None,
    ) -> JobModel:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        job.status = "completed"
        job.result = result
        job.error = None
        job.last_error = None
        job.progress = 100
        job.completed_at = now
        job.claim_token = None
        job.claimed_at = None
        job.lease_until = None
        job.updated_at = now
        await self.session.flush()
        return job

    async def fail(
        self,
        job: JobModel,
        error: dict[str, Any],
        *,
        now: datetime | None = None,
        retryable: bool = True,
    ) -> JobModel:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        job.last_error = error
        job.error = error
        job.updated_at = now
        max_attempts = job.max_attempts or 3
        if not retryable or (job.attempts or 0) >= max_attempts:
            job.status = "failed"
            job.completed_at = now
            job.claim_token = None
            job.claimed_at = None
            job.lease_until = None
        else:
            job.status = "queued"
            job.claim_token = None
            job.claimed_at = None
            job.lease_until = None
            delay = min(300, 2 ** max(0, (job.attempts or 1) - 1))
            job.available_at = now + timedelta(seconds=delay)
        await self.session.flush()
        return job

    async def cancel(self, job: JobModel, *, now: datetime | None = None) -> JobModel:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        if job.status not in {"queued", "running"}:
            return job
        job.cancel_requested = True
        job.status = "cancelled"
        job.completed_at = now
        job.claim_token = None
        job.claimed_at = None
        job.lease_until = None
        job.updated_at = now
        await self.session.flush()
        return job

    async def recover_stale(self, *, now: datetime | None = None) -> int:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        result = await self.session.execute(
            select(JobModel)
            .where(
                JobModel.status == "running",
                or_(JobModel.lease_until < now, JobModel.lease_until.is_(None)),
                JobModel.cancel_requested.is_(False),
            )
            .with_for_update(skip_locked=True)
        )
        jobs = list(result.scalars().all())
        for job in jobs:
            job.status = "queued"
            job.claim_token = None
            job.claimed_at = None
            job.lease_until = None
            job.available_at = now
            job.updated_at = now
        if jobs:
            await self.session.flush()
        return len(jobs)
