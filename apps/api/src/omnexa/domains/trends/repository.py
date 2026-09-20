"""Trend Intelligence repository."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.trends.models import (
    TrendClusterModel,
    TrendScoreModel,
    TrendSignalModel,
    TrendWatchlistModel,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TrendRepository:
    """Repository handling database operations for trend signals, clusters, scores, and watchlists."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # =========================================================================
    # Signals
    # =========================================================================

    async def create_signal(
        self,
        organization_id: UUID,
        topic: str,
        topic_key: str,
        region: str,
        language: str,
        source: str,
        raw_volume: float = 0.0,
        audience: str | None = None,
        time_bucket: str | None = None,
        observed_at: datetime | None = None,
        raw_metadata: dict[str, Any] | None = None,
        cluster_id: UUID | None = None,
    ) -> TrendSignalModel:
        if not time_bucket:
            now_dt = observed_at or _utcnow()
            year, week, _ = now_dt.isocalendar()
            time_bucket = f'{year}-W{week:02d}'

        signal = TrendSignalModel(
            organization_id=organization_id,
            cluster_id=cluster_id,
            topic=topic.strip(),
            topic_key=topic_key.strip().lower(),
            region=region.strip().upper(),
            language=language.strip().lower(),
            audience=audience.strip() if audience else None,
            source=source.strip().lower(),
            observed_at=observed_at or _utcnow(),
            time_bucket=time_bucket,
            raw_volume=max(0.0, float(raw_volume)),
            raw_metadata=raw_metadata or {},
        )
        self.session.add(signal)
        await self.session.flush()
        return signal

    async def get_signal(self, organization_id: UUID, signal_id: UUID) -> TrendSignalModel | None:
        stmt = select(TrendSignalModel).where(
            TrendSignalModel.id == signal_id,
            TrendSignalModel.organization_id == organization_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_signals(
        self,
        organization_id: UUID,
        cluster_id: UUID | None = None,
        topic_key: str | None = None,
        source: str | None = None,
        region: str | None = None,
        language: str | None = None,
        time_bucket: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[TrendSignalModel], int]:
        stmt = select(TrendSignalModel).where(TrendSignalModel.organization_id == organization_id)
        count_stmt = select(func.count(TrendSignalModel.id)).where(
            TrendSignalModel.organization_id == organization_id
        )

        if cluster_id:
            stmt = stmt.where(TrendSignalModel.cluster_id == cluster_id)
            count_stmt = count_stmt.where(TrendSignalModel.cluster_id == cluster_id)
        if topic_key:
            stmt = stmt.where(TrendSignalModel.topic_key == topic_key.lower().strip())
            count_stmt = count_stmt.where(TrendSignalModel.topic_key == topic_key.lower().strip())
        if source:
            stmt = stmt.where(TrendSignalModel.source == source.lower().strip())
            count_stmt = count_stmt.where(TrendSignalModel.source == source.lower().strip())
        if region:
            stmt = stmt.where(TrendSignalModel.region == region.upper().strip())
            count_stmt = count_stmt.where(TrendSignalModel.region == region.upper().strip())
        if language:
            stmt = stmt.where(TrendSignalModel.language == language.lower().strip())
            count_stmt = count_stmt.where(TrendSignalModel.language == language.lower().strip())
        if time_bucket:
            stmt = stmt.where(TrendSignalModel.time_bucket == time_bucket.strip())
            count_stmt = count_stmt.where(TrendSignalModel.time_bucket == time_bucket.strip())

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = (
            stmt.order_by(TrendSignalModel.observed_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total

    async def get_unclustered_signals(
        self, organization_id: UUID, limit: int = 500
    ) -> list[TrendSignalModel]:
        stmt = (
            select(TrendSignalModel)
            .where(
                TrendSignalModel.organization_id == organization_id,
                TrendSignalModel.cluster_id.is_(None),
            )
            .order_by(TrendSignalModel.observed_at.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def assign_signals_to_cluster(
        self, organization_id: UUID, signal_ids: list[UUID], cluster_id: UUID
    ) -> None:
        if not signal_ids:
            return
        stmt = select(TrendSignalModel).where(
            TrendSignalModel.organization_id == organization_id,
            TrendSignalModel.id.in_(signal_ids),
        )
        res = await self.session.execute(stmt)
        for signal in res.scalars().all():
            signal.cluster_id = cluster_id
        await self.session.flush()

    async def get_signals_for_cluster(
        self, organization_id: UUID, cluster_id: UUID, limit: int = 50
    ) -> list[TrendSignalModel]:
        stmt = (
            select(TrendSignalModel)
            .where(
                TrendSignalModel.organization_id == organization_id,
                TrendSignalModel.cluster_id == cluster_id,
            )
            .order_by(TrendSignalModel.observed_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    # =========================================================================
    # Clusters
    # =========================================================================

    async def create_cluster(
        self,
        organization_id: UUID,
        name: str,
        primary_topic: str,
        cluster_key: str | None = None,
        aliases: list[str] | None = None,
        category: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> TrendClusterModel:
        if not cluster_key:
            cluster_key = primary_topic.lower().strip().replace(' ', '-')

        cluster = TrendClusterModel(
            organization_id=organization_id,
            cluster_key=cluster_key.strip().lower(),
            name=name.strip(),
            primary_topic=primary_topic.strip(),
            aliases=aliases or [],
            category=category.strip() if category else None,
            status='active',
            signal_count=0,
            latest_momentum_score=0.0,
            latest_composite_score=0.0,
            metadata_json=metadata_json or {},
        )
        self.session.add(cluster)
        await self.session.flush()
        return cluster

    async def get_cluster(
        self, organization_id: UUID, cluster_id: UUID
    ) -> TrendClusterModel | None:
        stmt = select(TrendClusterModel).where(
            TrendClusterModel.id == cluster_id,
            TrendClusterModel.organization_id == organization_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_cluster_by_key(
        self, organization_id: UUID, cluster_key: str
    ) -> TrendClusterModel | None:
        stmt = select(TrendClusterModel).where(
            TrendClusterModel.organization_id == organization_id,
            TrendClusterModel.cluster_key == cluster_key.strip().lower(),
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_clusters(
        self,
        organization_id: UUID,
        status: str | None = None,
        category: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[TrendClusterModel], int]:
        stmt = select(TrendClusterModel).where(TrendClusterModel.organization_id == organization_id)
        count_stmt = select(func.count(TrendClusterModel.id)).where(
            TrendClusterModel.organization_id == organization_id
        )

        if status:
            stmt = stmt.where(TrendClusterModel.status == status)
            count_stmt = count_stmt.where(TrendClusterModel.status == status)
        if category:
            stmt = stmt.where(TrendClusterModel.category == category)
            count_stmt = count_stmt.where(TrendClusterModel.category == category)

        total_res = await self.session.execute(count_stmt)
        total = total_res.scalar() or 0

        stmt = (
            stmt.order_by(TrendClusterModel.latest_composite_score.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        rows_res = await self.session.execute(stmt)
        return list(rows_res.scalars().all()), total

    async def delete_cluster(self, organization_id: UUID, cluster_id: UUID) -> bool:
        stmt = delete(TrendClusterModel).where(
            TrendClusterModel.id == cluster_id,
            TrendClusterModel.organization_id == organization_id,
        )
        res = await self.session.execute(stmt)
        return bool(getattr(res, 'rowcount', 0))

    # =========================================================================
    # Scores & Radar
    # =========================================================================

    async def upsert_score(
        self,
        organization_id: UUID,
        cluster_id: UUID,
        time_bucket: str,
        region: str,
        language: str,
        momentum_score: float,
        market_relevance_score: float,
        language_relevance_score: float,
        commercial_intent_score: float,
        competition_score: float,
        search_opportunity_score: float,
        composite_score: float,
        confidence: float,
        dimension_weights: dict[str, Any],
        sample_size: int,
        contributing_sources: list[str],
        score_version: str = 'v1.0.0',
    ) -> TrendScoreModel:
        stmt = select(TrendScoreModel).where(
            TrendScoreModel.organization_id == organization_id,
            TrendScoreModel.cluster_id == cluster_id,
            TrendScoreModel.time_bucket == time_bucket,
            TrendScoreModel.region == region.upper().strip(),
            TrendScoreModel.language == language.lower().strip(),
            TrendScoreModel.score_version == score_version,
        )
        res = await self.session.execute(stmt)
        existing = res.scalars().first()

        if existing:
            existing.momentum_score = momentum_score
            existing.market_relevance_score = market_relevance_score
            existing.language_relevance_score = language_relevance_score
            existing.commercial_intent_score = commercial_intent_score
            existing.competition_score = competition_score
            existing.search_opportunity_score = search_opportunity_score
            existing.composite_score = composite_score
            existing.confidence = confidence
            existing.dimension_weights = dimension_weights
            existing.sample_size = sample_size
            existing.contributing_sources = contributing_sources
            await self.session.flush()
            return existing

        new_score = TrendScoreModel(
            organization_id=organization_id,
            cluster_id=cluster_id,
            time_bucket=time_bucket,
            region=region.upper().strip(),
            language=language.lower().strip(),
            score_version=score_version,
            momentum_score=momentum_score,
            market_relevance_score=market_relevance_score,
            language_relevance_score=language_relevance_score,
            commercial_intent_score=commercial_intent_score,
            competition_score=competition_score,
            search_opportunity_score=search_opportunity_score,
            composite_score=composite_score,
            confidence=confidence,
            dimension_weights=dimension_weights,
            sample_size=sample_size,
            contributing_sources=contributing_sources,
        )
        self.session.add(new_score)
        await self.session.flush()
        return new_score

    async def get_score_history(
        self,
        organization_id: UUID,
        cluster_id: UUID,
        region: str | None = None,
        language: str | None = None,
        limit: int = 12,
    ) -> list[TrendScoreModel]:
        stmt = (
            select(TrendScoreModel)
            .where(
                TrendScoreModel.organization_id == organization_id,
                TrendScoreModel.cluster_id == cluster_id,
            )
            .order_by(TrendScoreModel.time_bucket.desc())
            .limit(limit)
        )
        if region:
            stmt = stmt.where(TrendScoreModel.region == region.upper().strip())
        if language:
            stmt = stmt.where(TrendScoreModel.language == language.lower().strip())
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def query_radar_scores(
        self,
        organization_id: UUID,
        time_bucket: str | None = None,
        region: str | None = None,
        language: str | None = None,
        min_composite_score: float = 0.0,
        category: str | None = None,
        limit: int = 100,
    ) -> list[tuple[TrendScoreModel, TrendClusterModel]]:
        stmt = (
            select(TrendScoreModel, TrendClusterModel)
            .join(TrendClusterModel, TrendScoreModel.cluster_id == TrendClusterModel.id)
            .where(
                TrendScoreModel.organization_id == organization_id,
                TrendScoreModel.composite_score >= min_composite_score,
            )
        )
        if time_bucket:
            stmt = stmt.where(TrendScoreModel.time_bucket == time_bucket.strip())
        if region and region.upper() != 'ALL':
            stmt = stmt.where(TrendScoreModel.region == region.upper().strip())
        if language and language.lower() != 'all':
            stmt = stmt.where(TrendScoreModel.language == language.lower().strip())
        if category:
            stmt = stmt.where(TrendClusterModel.category == category.strip())

        stmt = stmt.order_by(TrendScoreModel.composite_score.desc()).limit(limit)
        res = await self.session.execute(stmt)
        return [(row[0], row[1]) for row in res.all()]

    # =========================================================================
    # Watchlists
    # =========================================================================

    async def create_watchlist_item(
        self,
        organization_id: UUID,
        topic_name: str,
        cluster_id: UUID | None = None,
        target_region: str | None = None,
        target_language: str | None = None,
        alert_threshold: float = 70.0,
        notes: str | None = None,
        tags: list[str] | None = None,
    ) -> TrendWatchlistModel:
        item = TrendWatchlistModel(
            organization_id=organization_id,
            cluster_id=cluster_id,
            topic_name=topic_name.strip(),
            target_region=target_region.strip().upper() if target_region else None,
            target_language=target_language.strip().lower() if target_language else None,
            alert_threshold=alert_threshold,
            notes=notes,
            tags=tags or [],
            is_active=True,
        )
        self.session.add(item)
        await self.session.flush()
        return item

    async def get_watchlist_item(
        self, organization_id: UUID, item_id: UUID
    ) -> TrendWatchlistModel | None:
        stmt = select(TrendWatchlistModel).where(
            TrendWatchlistModel.id == item_id,
            TrendWatchlistModel.organization_id == organization_id,
        )
        res = await self.session.execute(stmt)
        return res.scalars().first()

    async def get_watchlist_item_by_topic(
        self, organization_id: UUID, topic_name: str
    ) -> TrendWatchlistModel | None:
        stmt = select(TrendWatchlistModel).where(
            TrendWatchlistModel.organization_id == organization_id,
            func.lower(TrendWatchlistModel.topic_name) == topic_name.strip().lower(),
        )
        res = await self.session.execute(stmt)
        return res.scalars().first()

    async def list_watchlist_items(
        self, organization_id: UUID, is_active: bool | None = None
    ) -> list[TrendWatchlistModel]:
        stmt = select(TrendWatchlistModel).where(
            TrendWatchlistModel.organization_id == organization_id
        )
        if is_active is not None:
            stmt = stmt.where(TrendWatchlistModel.is_active == is_active)
        stmt = stmt.order_by(TrendWatchlistModel.created_at.desc())
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def delete_watchlist_item(self, organization_id: UUID, item_id: UUID) -> bool:
        stmt = delete(TrendWatchlistModel).where(
            TrendWatchlistModel.id == item_id,
            TrendWatchlistModel.organization_id == organization_id,
        )
        res = await self.session.execute(stmt)
        return bool(getattr(res, 'rowcount', 0))
