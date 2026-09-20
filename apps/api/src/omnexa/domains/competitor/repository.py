"""Competitor and Market Intelligence repository."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.competitor.models import (
    CompetitorKeywordRankingModel,
    CompetitorModel,
    MarketModel,
    MarketSignalModel,
)


class CompetitorRepository:
    """Repository handling database operations for competitors, markets, rankings, and signals."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # =========================================================================
    # Competitor CRUD
    # =========================================================================

    async def create_competitor(
        self,
        organization_id: UUID,
        domain: str,
        name: str,
        description: str | None = None,
        target_markets: list[str] | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> CompetitorModel:
        competitor = CompetitorModel(
            organization_id=organization_id,
            domain=domain.lower().strip(),
            name=name.strip(),
            description=description,
            target_markets=target_markets or [],
            status='active',
            metrics_summary={},
            metadata_json=metadata_json or {},
        )
        self.session.add(competitor)
        await self.session.flush()
        return competitor

    async def get_competitor(
        self, organization_id: UUID, competitor_id: UUID
    ) -> CompetitorModel | None:
        stmt = select(CompetitorModel).where(
            CompetitorModel.id == competitor_id,
            CompetitorModel.organization_id == organization_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_competitor_by_domain(
        self, organization_id: UUID, domain: str
    ) -> CompetitorModel | None:
        stmt = select(CompetitorModel).where(
            CompetitorModel.organization_id == organization_id,
            CompetitorModel.domain == domain.lower().strip(),
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_competitors(
        self,
        organization_id: UUID,
        page: int = 1,
        limit: int = 50,
        status: str | None = None,
    ) -> tuple[list[CompetitorModel], int]:
        stmt = select(CompetitorModel).where(CompetitorModel.organization_id == organization_id)
        count_stmt = select(func.count(CompetitorModel.id)).where(
            CompetitorModel.organization_id == organization_id
        )

        if status:
            stmt = stmt.where(CompetitorModel.status == status)
            count_stmt = count_stmt.where(CompetitorModel.status == status)

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = (
            stmt.order_by(CompetitorModel.created_at.desc()).offset((page - 1) * limit).limit(limit)
        )
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total

    async def delete_competitor(self, organization_id: UUID, competitor_id: UUID) -> bool:
        stmt = delete(CompetitorModel).where(
            CompetitorModel.id == competitor_id,
            CompetitorModel.organization_id == organization_id,
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        rowcount = getattr(res, 'rowcount', 0)
        return int(rowcount or 0) > 0

    # =========================================================================
    # Market CRUD
    # =========================================================================

    async def create_market(
        self,
        organization_id: UUID,
        name: str,
        market_key: str,
        region: str = 'global',
        language: str = 'en',
        industry: str | None = None,
        target_keywords: list[str] | None = None,
        competitor_ids: list[str] | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> MarketModel:
        market = MarketModel(
            organization_id=organization_id,
            name=name.strip(),
            market_key=market_key.strip().lower(),
            region=region.strip(),
            language=language.strip(),
            industry=industry,
            target_keywords=target_keywords or [],
            competitor_ids=competitor_ids or [],
            metadata_json=metadata_json or {},
        )
        self.session.add(market)
        await self.session.flush()
        return market

    async def get_market(self, organization_id: UUID, market_id: UUID) -> MarketModel | None:
        stmt = select(MarketModel).where(
            MarketModel.id == market_id,
            MarketModel.organization_id == organization_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_market_by_key(self, organization_id: UUID, market_key: str) -> MarketModel | None:
        stmt = select(MarketModel).where(
            MarketModel.organization_id == organization_id,
            MarketModel.market_key == market_key.strip().lower(),
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_markets(
        self, organization_id: UUID, page: int = 1, limit: int = 50
    ) -> tuple[list[MarketModel], int]:
        stmt = select(MarketModel).where(MarketModel.organization_id == organization_id)
        count_stmt = select(func.count(MarketModel.id)).where(
            MarketModel.organization_id == organization_id
        )

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = stmt.order_by(MarketModel.created_at.desc()).offset((page - 1) * limit).limit(limit)
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total

    async def delete_market(self, organization_id: UUID, market_id: UUID) -> bool:
        stmt = delete(MarketModel).where(
            MarketModel.id == market_id,
            MarketModel.organization_id == organization_id,
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        rowcount = getattr(res, 'rowcount', 0)
        return int(rowcount or 0) > 0

    # =========================================================================
    # Keyword Rankings
    # =========================================================================

    async def save_keyword_rankings(
        self, rankings: list[CompetitorKeywordRankingModel]
    ) -> list[CompetitorKeywordRankingModel]:
        for r in rankings:
            self.session.add(r)
        await self.session.flush()
        return rankings

    async def list_keyword_rankings_for_competitor(
        self,
        organization_id: UUID,
        competitor_id: UUID,
        keyword: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[CompetitorKeywordRankingModel], int]:
        stmt = select(CompetitorKeywordRankingModel).where(
            CompetitorKeywordRankingModel.organization_id == organization_id,
            CompetitorKeywordRankingModel.competitor_id == competitor_id,
        )
        count_stmt = select(func.count(CompetitorKeywordRankingModel.id)).where(
            CompetitorKeywordRankingModel.organization_id == organization_id,
            CompetitorKeywordRankingModel.competitor_id == competitor_id,
        )

        if keyword:
            stmt = stmt.where(CompetitorKeywordRankingModel.keyword.ilike(f'%{keyword}%'))
            count_stmt = count_stmt.where(
                CompetitorKeywordRankingModel.keyword.ilike(f'%{keyword}%')
            )

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = (
            stmt.order_by(CompetitorKeywordRankingModel.position.asc()).offset(offset).limit(limit)
        )
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total

    async def get_rankings_for_competitors(
        self, organization_id: UUID, competitor_ids: list[UUID] | None = None
    ) -> list[CompetitorKeywordRankingModel]:
        stmt = select(CompetitorKeywordRankingModel).where(
            CompetitorKeywordRankingModel.organization_id == organization_id
        )
        if competitor_ids:
            stmt = stmt.where(CompetitorKeywordRankingModel.competitor_id.in_(competitor_ids))

        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all())

    # =========================================================================
    # Market Signals
    # =========================================================================

    async def save_market_signal(self, signal: MarketSignalModel) -> MarketSignalModel:
        self.session.add(signal)
        await self.session.flush()
        return signal

    async def list_market_signals(
        self,
        organization_id: UUID,
        market_id: UUID | None = None,
        signal_type: str | None = None,
        severity: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MarketSignalModel], int]:
        stmt = select(MarketSignalModel).where(MarketSignalModel.organization_id == organization_id)
        count_stmt = select(func.count(MarketSignalModel.id)).where(
            MarketSignalModel.organization_id == organization_id
        )

        if market_id:
            stmt = stmt.where(MarketSignalModel.market_id == market_id)
            count_stmt = count_stmt.where(MarketSignalModel.market_id == market_id)
        if signal_type:
            stmt = stmt.where(MarketSignalModel.signal_type == signal_type)
            count_stmt = count_stmt.where(MarketSignalModel.signal_type == signal_type)
        if severity:
            stmt = stmt.where(MarketSignalModel.severity == severity)
            count_stmt = count_stmt.where(MarketSignalModel.severity == severity)

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = stmt.order_by(MarketSignalModel.detected_at.desc()).offset(offset).limit(limit)
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total
