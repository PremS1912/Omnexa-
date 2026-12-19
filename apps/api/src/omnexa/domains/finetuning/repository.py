"""Fine-tuning repository — tenant isolation at the query layer (ADR-0004)."""

from typing import TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.db.base import Base
from omnexa.domains.finetuning.models import (
    EvalCase,
    EvalComparison,
    EvalRun,
    EvalSuite,
    ModelAdapter,
    TrainingDataset,
    TrainingExample,
    TrainingJob,
)

T = TypeVar("T", bound=Base)


class FineTuningRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, record: T) -> T:
        self.session.add(record)
        await self.session.flush()
        return record

    async def _get(self, model: type[T], organization_id: UUID, record_id: UUID) -> T | None:
        result = await self.session.execute(
            select(model).where(
                model.id == record_id,  # type: ignore[attr-defined]
                model.organization_id == organization_id,  # type: ignore[attr-defined]
            )
        )
        return result.scalar_one_or_none()

    async def _list(self, model: type[T], organization_id: UUID, limit: int = 50) -> list[T]:
        result = await self.session.execute(
            select(model)
            .where(model.organization_id == organization_id)  # type: ignore[attr-defined]
            .order_by(model.created_at.desc())  # type: ignore[attr-defined]
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_dataset(self, org_id: UUID, dataset_id: UUID) -> TrainingDataset | None:
        return await self._get(TrainingDataset, org_id, dataset_id)

    async def list_datasets(self, org_id: UUID, limit: int = 50) -> list[TrainingDataset]:
        return await self._list(TrainingDataset, org_id, limit)

    async def list_examples(self, org_id: UUID, dataset_id: UUID) -> list[TrainingExample]:
        result = await self.session.execute(
            select(TrainingExample)
            .where(
                TrainingExample.organization_id == org_id,
                TrainingExample.dataset_id == dataset_id,
            )
            .order_by(TrainingExample.content_hash.asc())
        )
        return list(result.scalars().all())

    async def count_examples(self, org_id: UUID, dataset_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(TrainingExample)
            .where(
                TrainingExample.organization_id == org_id,
                TrainingExample.dataset_id == dataset_id,
            )
        )
        return int(result.scalar_one())

    async def get_suite(self, org_id: UUID, suite_id: UUID) -> EvalSuite | None:
        return await self._get(EvalSuite, org_id, suite_id)

    async def list_suites(self, org_id: UUID, limit: int = 50) -> list[EvalSuite]:
        return await self._list(EvalSuite, org_id, limit)

    async def list_cases(self, org_id: UUID, suite_id: UUID) -> list[EvalCase]:
        result = await self.session.execute(
            select(EvalCase)
            .where(EvalCase.organization_id == org_id, EvalCase.suite_id == suite_id)
            .order_by(EvalCase.created_at.asc())
        )
        return list(result.scalars().all())

    async def count_cases(self, org_id: UUID, suite_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(EvalCase)
            .where(EvalCase.organization_id == org_id, EvalCase.suite_id == suite_id)
        )
        return int(result.scalar_one())

    async def get_run(self, org_id: UUID, run_id: UUID) -> EvalRun | None:
        return await self._get(EvalRun, org_id, run_id)

    async def list_runs(self, org_id: UUID, suite_id: UUID) -> list[EvalRun]:
        result = await self.session.execute(
            select(EvalRun)
            .where(EvalRun.organization_id == org_id, EvalRun.suite_id == suite_id)
            .order_by(EvalRun.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_comparison(self, org_id: UUID, comparison_id: UUID) -> EvalComparison | None:
        return await self._get(EvalComparison, org_id, comparison_id)

    async def get_adapter(self, org_id: UUID, adapter_id: UUID) -> ModelAdapter | None:
        return await self._get(ModelAdapter, org_id, adapter_id)

    async def list_adapters(self, org_id: UUID, limit: int = 50) -> list[ModelAdapter]:
        return await self._list(ModelAdapter, org_id, limit)

    async def get_job(self, org_id: UUID, job_id: UUID) -> TrainingJob | None:
        return await self._get(TrainingJob, org_id, job_id)

    async def list_jobs(self, org_id: UUID, limit: int = 50) -> list[TrainingJob]:
        return await self._list(TrainingJob, org_id, limit)

    async def flush(self) -> None:
        await self.session.flush()
