"""Jobs domain service."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.jobs.repository import JobModel, JobsRepository
from omnexa.domains.jobs.schemas import JobCreate, JobResponse, JobStatus


class JobsService:
    def __init__(self, session: AsyncSession):
        self.repository = JobsRepository(session)

    async def create_job(self, organization_id: UUID, job_create: JobCreate) -> JobResponse:
        job_id = uuid4()
        now = datetime.now(UTC)

        job_data = {
            'id': job_id,
            'organization_id': organization_id,
            'type': job_create.type,
            'status': JobStatus.QUEUED,
            'payload': job_create.payload,
            'progress': 0,
            'idempotency_key': job_create.idempotency_key,
            'created_at': now,
            'updated_at': now,
        }

        job_model = await self.repository.create(job_data)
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

    def _to_response(self, job: JobModel) -> JobResponse:
        return JobResponse.model_validate(job)
