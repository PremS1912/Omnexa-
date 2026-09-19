"""Jobs domain service."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.jobs.repository import JobModel, JobsRepository
from omnexa.domains.jobs.schemas import JobCreate, JobResponse, JobStatus


class JobsService:
    def __init__(self, session: AsyncSession):
        self.repository = JobsRepository(session)

    async def create_job(self, organization_id: UUID, job_create: JobCreate) -> JobResponse:
        if job_create.idempotency_key:
            existing = await self.repository.get_by_idempotency_key(
                organization_id,
                job_create.idempotency_key,
            )
            if existing is not None:
                return self._to_response(existing)
        job_id = uuid4()
        now = datetime.now(UTC).replace(tzinfo=None)
        job_data = {
            'id': job_id,
            'organization_id': organization_id,
            'type': job_create.type,
            'status': JobStatus.QUEUED.value,
            'payload': job_create.payload,
            'progress': 0,
            'idempotency_key': job_create.idempotency_key,
            'attempts': 0,
            'max_attempts': settings.worker_max_attempts,
            'available_at': now,
            'cancel_requested': False,
            'created_at': now,
            'updated_at': now,
        }
        job_model = JobModel(**job_data)
        self.repository.session.add(job_model)
        try:
            await self.repository.session.flush()
        except IntegrityError:
            await self.repository.session.rollback()
            if job_create.idempotency_key:
                existing = await self.repository.get_by_idempotency_key(
                    organization_id,
                    job_create.idempotency_key,
                )
                if existing is not None:
                    return self._to_response(existing)
            raise
        return self._to_response(job_model)

    async def get_job(self, organization_id: UUID, job_id: UUID) -> JobResponse | None:
        job_model = await self.repository.get_by_id(organization_id, job_id)
        if job_model:
            return self._to_response(job_model)
        return None

    async def list_jobs(
        self,
        organization_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 20,
        status: JobStatus | None = None,
        type: str | None = None,
    ) -> list[JobResponse]:
        jobs = await self.repository.list(
            organization_id=organization_id,
            cursor=cursor,
            limit=limit,
            status=status,
            type=type,
        )
        return [self._to_response(job) for job in jobs]

    async def claim_next(self, worker_id: str, *, lease_seconds: int = 30) -> JobResponse | None:
        job = await self.repository.claim_next(worker_id, lease_seconds=lease_seconds)
        return self._to_response(job) if job else None

    async def complete_job(
        self,
        job_id: UUID,
        claim_token: str,
        result: dict[str, Any],
    ) -> JobResponse | None:
        job = await self.repository.get_by_claim(job_id, claim_token)
        if job is None or job.cancel_requested:
            return None
        return self._to_response(await self.repository.complete(job, result))

    async def fail_job(
        self,
        job_id: UUID,
        claim_token: str,
        error: dict[str, Any],
    ) -> JobResponse | None:
        job = await self.repository.get_by_claim(job_id, claim_token)
        if job is None or job.cancel_requested:
            return None
        return self._to_response(await self.repository.fail(job, error))

    async def cancel_job(self, organization_id: UUID, job_id: UUID) -> JobResponse | None:
        job = await self.repository.get_by_id_for_update(organization_id, job_id)
        if job is None:
            return None
        return self._to_response(await self.repository.cancel(job))

    async def renew_lease(self, job_id: UUID, claim_token: str) -> bool:
        return await self.repository.renew_lease(
            job_id,
            claim_token,
            settings.worker_lease_seconds,
        )

    async def cancel_claimed_job(self, job_id: UUID, claim_token: str) -> bool:
        return await self.repository.cancel_claimed(job_id, claim_token)

    async def requeue_claimed_job(self, job_id: UUID, claim_token: str) -> bool:
        return await self.repository.requeue_claimed(job_id, claim_token)

    async def recover_stale_jobs(self) -> int:
        return await self.repository.recover_stale()

    def _to_response(self, job: JobModel) -> JobResponse:
        return JobResponse.model_validate(job)
