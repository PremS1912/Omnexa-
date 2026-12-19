"""Trend Intelligence domain service."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.trends.models import (
    TrendClusterModel,
    TrendWatchlistModel,
)
from omnexa.domains.trends.repository import TrendRepository
from omnexa.domains.trends.schemas import (
    RadarItemResponse,
    RadarViewResponse,
    TrendClusterAndScoreRequest,
    TrendClusterAndScoreResponse,
    TrendClusterCreateRequest,
    TrendClusterListResponse,
    TrendClusterResponse,
    TrendClusterUpdateRequest,
    TrendDrillDownResponse,
    TrendScoreResponse,
    TrendSignalBatchIngestRequest,
    TrendSignalCreateRequest,
    TrendSignalListResponse,
    TrendSignalResponse,
    TrendSignalSyncResponse,
    TrendWatchlistCreateRequest,
    TrendWatchlistListResponse,
    TrendWatchlistResponse,
    TrendWatchlistUpdateRequest,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def _slugify(text: str) -> str:
    """Produce a normalized lowercase key."""
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", "", text.strip().lower())
    return re.sub(r"[\s_]+", "-", cleaned).strip("-")


COMMERCIAL_TOKENS = {
    "buy",
    "pricing",
    "price",
    "cost",
    "review",
    "reviews",
    "platform",
    "software",
    "tool",
    "tools",
    "best",
    "solution",
    "solutions",
    "agency",
    "consulting",
    "service",
    "services",
    "enterprise",
    "features",
    "alternative",
    "alternatives",
    "vs",
    "compare",
    "trial",
    "demo",
}

DIMENSION_WEIGHTS = {
    "momentum": 0.30,
    "market_relevance": 0.20,
    "commercial_intent": 0.15,
    "search_opportunity": 0.15,
    "language_relevance": 0.10,
    "low_competition": 0.10,
}


class TrendService:
    """Core domain logic for Trend Signals, Topic Clusters, Multi-dimension Scoring, and Radar queries."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = TrendRepository(session)

    # =========================================================================
    # Signals Ingestion
    # =========================================================================

    async def ingest_signal(
        self,
        organization_id: UUID,
        payload: TrendSignalCreateRequest,
    ) -> TrendSignalResponse:
        topic_key = _slugify(payload.topic)

        # Check for existing cluster match
        cluster = await self.repo.get_cluster_by_key(organization_id, topic_key)
        cluster_id = cluster.id if cluster else None

        signal = await self.repo.create_signal(
            organization_id=organization_id,
            topic=payload.topic,
            topic_key=topic_key,
            region=payload.region,
            language=payload.language,
            source=payload.source,
            raw_volume=payload.raw_volume,
            audience=payload.audience,
            time_bucket=payload.time_bucket,
            observed_at=payload.observed_at,
            raw_metadata=payload.raw_metadata,
            cluster_id=cluster_id,
        )
        await self.session.commit()
        return TrendSignalResponse.model_validate(signal)

    async def batch_ingest_signals(
        self,
        organization_id: UUID,
        payload: TrendSignalBatchIngestRequest,
    ) -> list[TrendSignalResponse]:
        results: list[TrendSignalResponse] = []
        for s in payload.signals:
            res = await self.ingest_signal(organization_id, s)
            results.append(res)
        return results

    async def sync_signals_from_gsc(
        self,
        organization_id: UUID,
        *,
        region: str = "GLOBAL",
        language: str = "en",
        limit: int = 500,
    ) -> TrendSignalSyncResponse:
        """Ingest trend signals from real Google Search Console data (P21).

        Source: ``seo_metric_observations`` query/impressions rows written
        by the GSC sync (P19, via the integrations executor with the
        org's own Google credentials). Each (query, ISO week) becomes one
        signal with raw_volume = summed impressions. Without a GSC
        connection or synced observations this returns an honest
        ``unavailable`` state and creates nothing — signals are never
        fabricated. Re-running is idempotent (existing signals skipped).
        """
        from sqlalchemy import select

        from omnexa.domains.seo.models import SEOMetricObservationModel
        from omnexa.domains.seo.repository import SEORepository
        from omnexa.domains.trends.models import TrendSignalModel

        sites, _ = await SEORepository(self.session).list_sites(organization_id)
        if not any(site.gsc_connection_id for site in sites):
            return TrendSignalSyncResponse(
                status="unavailable",
                source="google_search_console",
                created_count=0,
                skipped_existing_count=0,
                observations_seen=0,
                reason=(
                    "No Google Search Console connection for this "
                    "organization; connect GSC and sync SEO data first."
                ),
            )

        result = await self.session.execute(
            select(SEOMetricObservationModel)
            .where(
                SEOMetricObservationModel.organization_id == organization_id,
                SEOMetricObservationModel.entity_type == "query",
                SEOMetricObservationModel.metric == "impressions",
                SEOMetricObservationModel.source == "google_search_console",
            )
            .order_by(SEOMetricObservationModel.time_bucket.asc())
            .limit(limit)
        )
        observations = list(result.scalars().all())
        if not observations:
            return TrendSignalSyncResponse(
                status="unavailable",
                source="google_search_console",
                created_count=0,
                skipped_existing_count=0,
                observations_seen=0,
                reason="GSC connected but no query impressions synced yet; run an SEO GSC sync first.",
            )

        # Aggregate impressions per (query, ISO week).
        aggregated: dict[tuple[str, str], dict[str, object]] = {}
        for obs in observations:
            try:
                day = datetime.strptime(obs.time_bucket[:10], "%Y-%m-%d")
            except ValueError:
                continue
            year, week, _ = day.isocalendar()
            bucket = f"{year}-W{week:02d}"
            key = (_slugify(obs.entity_id), bucket)
            entry = aggregated.setdefault(
                key,
                {"topic": obs.entity_id, "volume": 0.0, "observed_at": day},
            )
            entry["volume"] = float(entry["volume"]) + float(obs.value)  # type: ignore[arg-type]
            if day > entry["observed_at"]:  # type: ignore[operator]
                entry["observed_at"] = day

        existing_result = await self.session.execute(
            select(TrendSignalModel.topic_key, TrendSignalModel.time_bucket).where(
                TrendSignalModel.organization_id == organization_id,
                TrendSignalModel.source == "google_search_console",
            )
        )
        existing = {(row[0], row[1]) for row in existing_result.all()}

        created = 0
        skipped = 0
        for (topic_key, bucket), entry in sorted(aggregated.items()):
            if (topic_key, bucket) in existing:
                skipped += 1
                continue
            cluster = await self.repo.get_cluster_by_key(organization_id, topic_key)
            await self.repo.create_signal(
                organization_id=organization_id,
                topic=str(entry["topic"]),
                topic_key=topic_key,
                region=region,
                language=language,
                source="google_search_console",
                raw_volume=float(entry["volume"]),  # type: ignore[arg-type]
                audience=None,
                time_bucket=bucket,
                observed_at=entry["observed_at"],  # type: ignore[arg-type]
                raw_metadata={
                    "metric": "impressions",
                    "derived_from": "seo_metric_observations",
                },
                cluster_id=cluster.id if cluster else None,
            )
            created += 1
        await self.session.commit()
        return TrendSignalSyncResponse(
            status="completed",
            source="google_search_console",
            created_count=created,
            skipped_existing_count=skipped,
            observations_seen=len(observations),
        )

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
    ) -> TrendSignalListResponse:
        items, total = await self.repo.list_signals(
            organization_id=organization_id,
            cluster_id=cluster_id,
            topic_key=topic_key,
            source=source,
            region=region,
            language=language,
            time_bucket=time_bucket,
            page=page,
            limit=limit,
        )
        return TrendSignalListResponse(
            items=[TrendSignalResponse.model_validate(i) for i in items],
            total=total,
            page=page,
            limit=limit,
        )

    # =========================================================================
    # Clusters Management
    # =========================================================================

    async def create_cluster(
        self,
        organization_id: UUID,
        payload: TrendClusterCreateRequest,
    ) -> TrendClusterResponse:
        cluster_key = payload.cluster_key or _slugify(payload.primary_topic)
        cluster = await self.repo.create_cluster(
            organization_id=organization_id,
            name=payload.name,
            primary_topic=payload.primary_topic,
            cluster_key=cluster_key,
            aliases=payload.aliases,
            category=payload.category,
            metadata_json=payload.metadata_json,
        )
        await self.session.commit()
        return TrendClusterResponse.model_validate(cluster)

    async def get_cluster(
        self,
        organization_id: UUID,
        cluster_id: UUID,
    ) -> TrendClusterResponse | None:
        cluster = await self.repo.get_cluster(organization_id, cluster_id)
        if not cluster:
            return None
        return TrendClusterResponse.model_validate(cluster)

    async def list_clusters(
        self,
        organization_id: UUID,
        status: str | None = None,
        category: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> TrendClusterListResponse:
        items, total = await self.repo.list_clusters(
            organization_id=organization_id,
            status=status,
            category=category,
            page=page,
            limit=limit,
        )
        return TrendClusterListResponse(
            items=[TrendClusterResponse.model_validate(i) for i in items],
            total=total,
            page=page,
            limit=limit,
        )

    async def update_cluster(
        self,
        organization_id: UUID,
        cluster_id: UUID,
        payload: TrendClusterUpdateRequest,
    ) -> TrendClusterResponse | None:
        cluster = await self.repo.get_cluster(organization_id, cluster_id)
        if not cluster:
            return None
        if payload.name is not None:
            cluster.name = payload.name
        if payload.primary_topic is not None:
            cluster.primary_topic = payload.primary_topic
        if payload.aliases is not None:
            cluster.aliases = payload.aliases
        if payload.category is not None:
            cluster.category = payload.category
        if payload.status is not None:
            cluster.status = payload.status
        if payload.metadata_json is not None:
            cluster.metadata_json = payload.metadata_json

        await self.session.commit()
        return TrendClusterResponse.model_validate(cluster)

    async def delete_cluster(self, organization_id: UUID, cluster_id: UUID) -> bool:
        res = await self.repo.delete_cluster(organization_id, cluster_id)
        await self.session.commit()
        return res

    async def cluster_unassigned_signals(
        self,
        organization_id: UUID,
        limit: int = 500,
    ) -> int:
        unassigned = await self.repo.get_unclustered_signals(organization_id, limit=limit)
        if not unassigned:
            return 0

        clusters_list, _ = await self.repo.list_clusters(organization_id, limit=1000)
        clusters_by_key: dict[str, TrendClusterModel] = {c.cluster_key: c for c in clusters_list}
        alias_to_cluster: dict[str, TrendClusterModel] = {}
        for c in clusters_list:
            for alias in c.aliases:
                alias_to_cluster[_slugify(alias)] = c

        clustered_count = 0
        for signal in unassigned:
            matched_cluster: TrendClusterModel | None = None
            if signal.topic_key in clusters_by_key:
                matched_cluster = clusters_by_key[signal.topic_key]
            elif signal.topic_key in alias_to_cluster:
                matched_cluster = alias_to_cluster[signal.topic_key]

            if not matched_cluster:
                matched_cluster = await self.repo.create_cluster(
                    organization_id=organization_id,
                    name=signal.topic,
                    primary_topic=signal.topic,
                    cluster_key=signal.topic_key,
                    aliases=[signal.topic],
                    category=signal.audience or "general",
                )
                clusters_by_key[signal.topic_key] = matched_cluster

            signal.cluster_id = matched_cluster.id
            matched_cluster.signal_count += 1
            sig_dt = _to_naive_utc(signal.observed_at)
            first_dt = _to_naive_utc(matched_cluster.first_observed_at)
            last_dt = _to_naive_utc(matched_cluster.last_observed_at)
            if sig_dt < first_dt:
                matched_cluster.first_observed_at = signal.observed_at
            if sig_dt > last_dt:
                matched_cluster.last_observed_at = signal.observed_at
            clustered_count += 1

        await self.session.flush()
        return clustered_count

    # =========================================================================
    # Momentum & Multidimensional Scoring
    # =========================================================================

    async def compute_and_save_scores(
        self,
        organization_id: UUID,
        time_bucket: str | None = None,
        region: str | None = None,
        language: str | None = None,
    ) -> int:
        if not time_bucket:
            now_dt = _utcnow()
            year, week, _ = now_dt.isocalendar()
            time_bucket = f"{year}-W{week:02d}"

        # Ensure all signals are clustered first
        await self.cluster_unassigned_signals(organization_id)

        clusters, _ = await self.repo.list_clusters(organization_id, limit=1000)
        scores_created = 0

        for cluster in clusters:
            signals = await self.repo.get_signals_for_cluster(
                organization_id, cluster.id, limit=200
            )
            if not signals:
                continue

            scopes: set[tuple[str, str]] = set()
            for s in signals:
                scopes.add((s.region, s.language))

            for reg, lang in scopes:
                if region and region.upper() != "ALL" and reg.upper() != region.upper():
                    continue
                if language and language.lower() != "all" and lang.lower() != language.lower():
                    continue

                curr_signals = [
                    s
                    for s in signals
                    if s.time_bucket == time_bucket and s.region == reg and s.language == lang
                ]
                prev_signals = [
                    s
                    for s in signals
                    if s.time_bucket != time_bucket and s.region == reg and s.language == lang
                ]

                curr_vol = (
                    sum(s.raw_volume for s in curr_signals)
                    if curr_signals
                    else (sum(s.raw_volume for s in signals) / max(1, len(signals)))
                )
                prev_vol = (
                    sum(s.raw_volume for s in prev_signals) / max(1, len(prev_signals))
                    if prev_signals
                    else 0.0
                )

                if prev_vol > 0:
                    raw_roc = (curr_vol - prev_vol) / max(1.0, prev_vol)
                    clamped_roc = max(-2.0, min(2.0, raw_roc))
                    momentum_score = round(max(0.0, min(100.0, 50.0 + clamped_roc * 25.0)), 2)
                else:
                    momentum_score = 60.0

                market_relevance_score = 70.0
                language_relevance_score = (
                    100.0 if lang.lower() in ("en", "de", "fr", "es") else 80.0
                )

                tokens = set(re.findall(r"[a-zA-Z0-9]+", cluster.primary_topic.lower()))
                for alias in cluster.aliases:
                    tokens.update(re.findall(r"[a-zA-Z0-9]+", alias.lower()))

                commercial_matches = tokens.intersection(COMMERCIAL_TOKENS)
                if len(commercial_matches) >= 2:
                    commercial_intent_score = 90.0
                elif len(commercial_matches) == 1:
                    commercial_intent_score = 75.0
                else:
                    commercial_intent_score = 45.0

                competition_score = 50.0
                vol_factor = min(100.0, (curr_vol / 1000.0) * 100.0) if curr_vol > 0 else 50.0
                search_opportunity_score = round(
                    vol_factor * (1.0 - (competition_score / 100.0) * 0.5), 2
                )

                composite_score = round(
                    DIMENSION_WEIGHTS["momentum"] * momentum_score
                    + DIMENSION_WEIGHTS["market_relevance"] * market_relevance_score
                    + DIMENSION_WEIGHTS["commercial_intent"] * commercial_intent_score
                    + DIMENSION_WEIGHTS["search_opportunity"] * search_opportunity_score
                    + DIMENSION_WEIGHTS["language_relevance"] * language_relevance_score
                    + DIMENSION_WEIGHTS["low_competition"] * (100.0 - competition_score),
                    2,
                )

                sample_size = len(curr_signals) if curr_signals else len(signals)
                sources = list(
                    {s.source for s in curr_signals}
                    if curr_signals
                    else {s.source for s in signals}
                )
                confidence = round(
                    min(
                        1.0,
                        min(1.0, sample_size / 5.0) * 0.6 + min(1.0, len(sources) / 3.0) * 0.4,
                    ),
                    2,
                )

                await self.repo.upsert_score(
                    organization_id=organization_id,
                    cluster_id=cluster.id,
                    time_bucket=time_bucket,
                    region=reg,
                    language=lang,
                    momentum_score=momentum_score,
                    market_relevance_score=market_relevance_score,
                    language_relevance_score=language_relevance_score,
                    commercial_intent_score=commercial_intent_score,
                    competition_score=competition_score,
                    search_opportunity_score=search_opportunity_score,
                    composite_score=composite_score,
                    confidence=confidence,
                    dimension_weights=DIMENSION_WEIGHTS,
                    sample_size=sample_size,
                    contributing_sources=sources,
                )

                cluster.latest_momentum_score = momentum_score
                cluster.latest_composite_score = composite_score
                scores_created += 1

        await self.session.commit()
        return scores_created

    async def cluster_and_score(
        self,
        organization_id: UUID,
        payload: TrendClusterAndScoreRequest,
    ) -> TrendClusterAndScoreResponse:
        now_dt = _utcnow()
        year, week, _ = now_dt.isocalendar()
        target_bucket = payload.time_bucket or f"{year}-W{week:02d}"

        signals_clustered = await self.cluster_unassigned_signals(organization_id)
        scores_calculated = await self.compute_and_save_scores(
            organization_id=organization_id,
            time_bucket=target_bucket,
            region=payload.region,
            language=payload.language,
        )
        clusters, _ = await self.repo.list_clusters(organization_id, limit=1000)

        return TrendClusterAndScoreResponse(
            clusters_processed=len(clusters),
            scores_calculated=scores_calculated,
            signals_clustered=signals_clustered,
            time_bucket=target_bucket,
            status="completed",
        )

    # =========================================================================
    # Radar View
    # =========================================================================

    async def get_radar_view(
        self,
        organization_id: UUID,
        view_type: str = "global",
        region: str | None = None,
        language: str | None = None,
        industry: str | None = None,
        audience: str | None = None,
        time_bucket: str | None = None,
        min_composite_score: float = 0.0,
        limit: int = 50,
    ) -> RadarViewResponse:
        if not time_bucket:
            now_dt = _utcnow()
            year, week, _ = now_dt.isocalendar()
            time_bucket = f"{year}-W{week:02d}"

        # Fetch active watchlists for cross-reference
        watchlist_items = await self.repo.list_watchlist_items(organization_id, is_active=True)
        watchlist_by_cluster: dict[UUID, TrendWatchlistModel] = {}
        watchlist_by_topic: dict[str, TrendWatchlistModel] = {}
        for w in watchlist_items:
            if w.cluster_id:
                watchlist_by_cluster[w.cluster_id] = w
            watchlist_by_topic[w.topic_name.lower().strip()] = w

        scored_pairs = await self.repo.query_radar_scores(
            organization_id=organization_id,
            time_bucket=time_bucket,
            region=region,
            language=language,
            min_composite_score=min_composite_score,
            category=industry,
            limit=limit,
        )

        items: list[RadarItemResponse] = []
        for score, cluster in scored_pairs:
            is_wl = (
                cluster.id in watchlist_by_cluster
                or cluster.primary_topic.lower().strip() in watchlist_by_topic
            )
            wl_obj = watchlist_by_cluster.get(
                cluster.id, watchlist_by_topic.get(cluster.primary_topic.lower().strip())
            )
            wl_id = wl_obj.id if wl_obj else None

            if view_type == "watchlist" and not is_wl:
                continue

            items.append(
                RadarItemResponse(
                    cluster_id=cluster.id,
                    cluster_key=cluster.cluster_key,
                    topic_name=cluster.name,
                    primary_topic=cluster.primary_topic,
                    category=cluster.category,
                    composite_score=score.composite_score,
                    momentum_score=score.momentum_score,
                    market_relevance_score=score.market_relevance_score,
                    commercial_intent_score=score.commercial_intent_score,
                    competition_score=score.competition_score,
                    search_opportunity_score=score.search_opportunity_score,
                    confidence=score.confidence,
                    sample_size=score.sample_size,
                    contributing_sources=score.contributing_sources,
                    time_bucket=score.time_bucket,
                    region=score.region,
                    language=score.language,
                    aliases=cluster.aliases,
                    status=cluster.status,
                    is_watchlisted=is_wl,
                    watchlist_id=wl_id,
                )
            )

        return RadarViewResponse(
            items=items,
            total=len(items),
            view_type=view_type,
            region=region,
            language=language,
            industry=industry,
            audience=audience,
            time_bucket=time_bucket,
            score_version="v1.0.0",
            weights=DIMENSION_WEIGHTS,
        )

    # =========================================================================
    # Drill-Down Explainability
    # =========================================================================

    async def get_cluster_drilldown(
        self,
        organization_id: UUID,
        cluster_id: UUID,
    ) -> TrendDrillDownResponse | None:
        cluster = await self.repo.get_cluster(organization_id, cluster_id)
        if not cluster:
            return None

        scores = await self.repo.get_score_history(organization_id, cluster_id, limit=12)
        current_score = scores[0] if scores else None
        signals = await self.repo.get_signals_for_cluster(organization_id, cluster_id, limit=50)

        sources_summary: dict[str, int] = {}
        for s in signals:
            sources_summary[s.source] = sources_summary.get(s.source, 0) + 1

        soundness_flags: list[str] = []
        if len(signals) < 3:
            soundness_flags.append("low_signal_sample_size")
        if len(sources_summary) == 1:
            soundness_flags.append("single_source_observation")
        if current_score and current_score.momentum_score >= 85.0:
            soundness_flags.append("high_velocity_surge")

        momentum_breakdown = {
            "momentum_score": current_score.momentum_score if current_score else 0.0,
            "signal_count": len(signals),
            "first_observed_at": cluster.first_observed_at.isoformat(),
            "last_observed_at": cluster.last_observed_at.isoformat(),
        }

        return TrendDrillDownResponse(
            cluster=TrendClusterResponse.model_validate(cluster),
            current_score=(
                TrendScoreResponse.model_validate(current_score) if current_score else None
            ),
            score_history=[TrendScoreResponse.model_validate(sc) for sc in scores],
            recent_signals=[TrendSignalResponse.model_validate(sig) for sig in signals],
            sources_summary=sources_summary,
            momentum_breakdown=momentum_breakdown,
            weights_breakdown=DIMENSION_WEIGHTS,
            soundness_flags=soundness_flags,
        )

    # =========================================================================
    # Watchlist Management
    # =========================================================================

    async def add_to_watchlist(
        self,
        organization_id: UUID,
        payload: TrendWatchlistCreateRequest,
    ) -> TrendWatchlistResponse:
        cluster_id = payload.cluster_id
        if not cluster_id:
            cluster = await self.repo.get_cluster_by_key(
                organization_id, _slugify(payload.topic_name)
            )
            if cluster:
                cluster_id = cluster.id

        item = await self.repo.create_watchlist_item(
            organization_id=organization_id,
            topic_name=payload.topic_name,
            cluster_id=cluster_id,
            target_region=payload.target_region,
            target_language=payload.target_language,
            alert_threshold=payload.alert_threshold,
            notes=payload.notes,
            tags=payload.tags,
        )
        await self.session.commit()
        return TrendWatchlistResponse.model_validate(item)

    async def list_watchlist(
        self,
        organization_id: UUID,
        is_active: bool | None = None,
    ) -> TrendWatchlistListResponse:
        items = await self.repo.list_watchlist_items(organization_id, is_active=is_active)
        return TrendWatchlistListResponse(
            items=[TrendWatchlistResponse.model_validate(it) for it in items],
            total=len(items),
        )

    async def update_watchlist_item(
        self,
        organization_id: UUID,
        item_id: UUID,
        payload: TrendWatchlistUpdateRequest,
    ) -> TrendWatchlistResponse | None:
        item = await self.repo.get_watchlist_item(organization_id, item_id)
        if not item:
            return None
        if payload.topic_name is not None:
            item.topic_name = payload.topic_name
        if payload.target_region is not None:
            item.target_region = payload.target_region.upper()
        if payload.target_language is not None:
            item.target_language = payload.target_language.lower()
        if payload.alert_threshold is not None:
            item.alert_threshold = payload.alert_threshold
        if payload.notes is not None:
            item.notes = payload.notes
        if payload.tags is not None:
            item.tags = payload.tags
        if payload.is_active is not None:
            item.is_active = payload.is_active

        await self.session.commit()
        return TrendWatchlistResponse.model_validate(item)

    async def delete_watchlist_item(
        self,
        organization_id: UUID,
        item_id: UUID,
    ) -> bool:
        res = await self.repo.delete_watchlist_item(organization_id, item_id)
        await self.session.commit()
        return res
