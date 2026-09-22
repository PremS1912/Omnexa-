"""Repository layer for Converged Intelligence Layer (Phase 36)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.domains.converged.models import (
    ConvergedIntelligenceRunModel,
    ConvergedRecommendationModel,
)


class ConvergedIntelligenceRepository:
    """Repository managing persistence for Converged Intelligence runs and recommendations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_run(self, run: ConvergedIntelligenceRunModel) -> ConvergedIntelligenceRunModel:
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_run(
        self, organization_id: UUID, run_id: UUID
    ) -> ConvergedIntelligenceRunModel | None:
        stmt = (
            select(ConvergedIntelligenceRunModel)
            .options(selectinload(ConvergedIntelligenceRunModel.recommendations))
            .where(
                ConvergedIntelligenceRunModel.organization_id == organization_id,
                ConvergedIntelligenceRunModel.id == run_id,
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_runs(
        self, organization_id: UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[ConvergedIntelligenceRunModel], int]:
        count_stmt = select(func.count(ConvergedIntelligenceRunModel.id)).where(
            ConvergedIntelligenceRunModel.organization_id == organization_id
        )
        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(ConvergedIntelligenceRunModel)
            .options(selectinload(ConvergedIntelligenceRunModel.recommendations))
            .where(ConvergedIntelligenceRunModel.organization_id == organization_id)
            .order_by(ConvergedIntelligenceRunModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def create_recommendation(
        self, rec: ConvergedRecommendationModel
    ) -> ConvergedRecommendationModel:
        self.session.add(rec)
        await self.session.flush()
        return rec

    async def get_recommendation(
        self, organization_id: UUID, rec_id: UUID
    ) -> ConvergedRecommendationModel | None:
        stmt = select(ConvergedRecommendationModel).where(
            ConvergedRecommendationModel.organization_id == organization_id,
            ConvergedRecommendationModel.id == rec_id,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_recommendations(
        self,
        organization_id: UUID,
        status: str | None = None,
        strategic_pillar: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ConvergedRecommendationModel], int]:
        filters: list[Any] = [ConvergedRecommendationModel.organization_id == organization_id]
        if status:
            filters.append(ConvergedRecommendationModel.status == status)
        if strategic_pillar:
            filters.append(ConvergedRecommendationModel.strategic_pillar == strategic_pillar)

        count_stmt = select(func.count(ConvergedRecommendationModel.id)).where(*filters)
        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(ConvergedRecommendationModel)
            .where(*filters)
            .order_by(ConvergedRecommendationModel.composite_score.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total
