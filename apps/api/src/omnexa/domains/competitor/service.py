"""Competitor and Market Intelligence service layer."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.competitor.models import (
    CompetitorKeywordRankingModel,
    MarketSignalModel,
)
from omnexa.domains.competitor.repository import CompetitorRepository
from omnexa.domains.competitor.schemas import (
    CompetitorBenchmarkItem,
    CompetitorBenchmarkResponse,
    CompetitorCreateRequest,
    CompetitorKeywordRankingCreateRequest,
    CompetitorKeywordRankingResponse,
    CompetitorListResponse,
    CompetitorResponse,
    CompetitorUpdateRequest,
    ContentGapAnalysisResponse,
    ContentGapItem,
    DetectSignalsRequest,
    KeywordGapAnalysisResponse,
    KeywordGapItem,
    KeywordGapSummary,
    MarketCreateRequest,
    MarketListResponse,
    MarketResponse,
    MarketShareOfVoiceResponse,
    MarketSignalListResponse,
    MarketSignalResponse,
    MarketUpdateRequest,
    ShareOfVoiceItem,
)
from omnexa.domains.seo.models import SEOMetricObservationModel
from omnexa.domains.seo.repository import SEORepository
from omnexa.domains.seo.service import SEOService


def _clean_domain(domain_input: str) -> str:
    cleaned = domain_input.strip().lower()
    if "://" in cleaned:
        parsed = urlparse(cleaned)
        cleaned = parsed.netloc or parsed.path
    cleaned = cleaned.split("/")[0].split(":")[0]
    return cleaned


class CompetitorService:
    """Service providing competitor benchmarking, gap analyses, and market intelligence."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = CompetitorRepository(session)
        self.seo_repository = SEORepository(session)
        self.seo_service = SEOService(session)

    # =========================================================================
    # Competitor Management
    # =========================================================================

    async def create_competitor(
        self, organization_id: UUID, payload: CompetitorCreateRequest
    ) -> CompetitorResponse:
        domain = _clean_domain(payload.domain)
        existing = await self.repository.get_competitor_by_domain(organization_id, domain)
        if existing:
            return CompetitorResponse.model_validate(existing)

        competitor = await self.repository.create_competitor(
            organization_id=organization_id,
            domain=domain,
            name=payload.name,
            description=payload.description,
            target_markets=payload.target_markets,
            metadata_json=payload.metadata_json,
        )
        return CompetitorResponse.model_validate(competitor)

    async def get_competitor(
        self, organization_id: UUID, competitor_id: UUID
    ) -> CompetitorResponse | None:
        comp = await self.repository.get_competitor(organization_id, competitor_id)
        if not comp:
            return None
        return CompetitorResponse.model_validate(comp)

    async def list_competitors(
        self, organization_id: UUID, page: int = 1, limit: int = 50, status: str | None = None
    ) -> CompetitorListResponse:
        items, total = await self.repository.list_competitors(
            organization_id, page=page, limit=limit, status=status
        )
        return CompetitorListResponse(
            items=[CompetitorResponse.model_validate(c) for c in items],
            total=total,
            page=page,
            limit=limit,
        )

    async def update_competitor(
        self, organization_id: UUID, competitor_id: UUID, payload: CompetitorUpdateRequest
    ) -> CompetitorResponse | None:
        comp = await self.repository.get_competitor(organization_id, competitor_id)
        if not comp:
            return None
        if payload.name is not None:
            comp.name = payload.name
        if payload.description is not None:
            comp.description = payload.description
        if payload.target_markets is not None:
            comp.target_markets = payload.target_markets
        if payload.status is not None:
            comp.status = payload.status
        if payload.metadata_json is not None:
            comp.metadata_json = payload.metadata_json
        await self.session.flush()
        return CompetitorResponse.model_validate(comp)

    async def delete_competitor(self, organization_id: UUID, competitor_id: UUID) -> bool:
        return await self.repository.delete_competitor(organization_id, competitor_id)

    # =========================================================================
    # Market Management
    # =========================================================================

    async def create_market(
        self, organization_id: UUID, payload: MarketCreateRequest
    ) -> MarketResponse:
        market_key = payload.market_key.strip().lower()
        existing = await self.repository.get_market_by_key(organization_id, market_key)
        if existing:
            return MarketResponse.model_validate(existing)

        market = await self.repository.create_market(
            organization_id=organization_id,
            name=payload.name,
            market_key=market_key,
            region=payload.region,
            language=payload.language,
            industry=payload.industry,
            target_keywords=payload.target_keywords,
            competitor_ids=payload.competitor_ids,
            metadata_json=payload.metadata_json,
        )
        return MarketResponse.model_validate(market)

    async def get_market(self, organization_id: UUID, market_id: UUID) -> MarketResponse | None:
        m = await self.repository.get_market(organization_id, market_id)
        if not m:
            return None
        return MarketResponse.model_validate(m)

    async def list_markets(
        self, organization_id: UUID, page: int = 1, limit: int = 50
    ) -> MarketListResponse:
        items, total = await self.repository.list_markets(organization_id, page=page, limit=limit)
        return MarketListResponse(
            items=[MarketResponse.model_validate(m) for m in items],
            total=total,
            page=page,
            limit=limit,
        )

    async def update_market(
        self, organization_id: UUID, market_id: UUID, payload: MarketUpdateRequest
    ) -> MarketResponse | None:
        m = await self.repository.get_market(organization_id, market_id)
        if not m:
            return None
        if payload.name is not None:
            m.name = payload.name
        if payload.region is not None:
            m.region = payload.region
        if payload.language is not None:
            m.language = payload.language
        if payload.industry is not None:
            m.industry = payload.industry
        if payload.target_keywords is not None:
            m.target_keywords = payload.target_keywords
        if payload.competitor_ids is not None:
            m.competitor_ids = payload.competitor_ids
        if payload.metadata_json is not None:
            m.metadata_json = payload.metadata_json
        await self.session.flush()
        return MarketResponse.model_validate(m)

    async def delete_market(self, organization_id: UUID, market_id: UUID) -> bool:
        return await self.repository.delete_market(organization_id, market_id)

    # =========================================================================
    # Keyword Ranking Recording & Telemetry
    # =========================================================================

    async def record_keyword_rankings(
        self,
        organization_id: UUID,
        competitor_id: UUID,
        payload: CompetitorKeywordRankingCreateRequest,
    ) -> list[CompetitorKeywordRankingResponse]:
        comp = await self.repository.get_competitor(organization_id, competitor_id)
        if not comp:
            raise ValueError("Competitor not found")

        entities: list[CompetitorKeywordRankingModel] = []
        observations: list[SEOMetricObservationModel] = []

        total_vol = 0
        total_pos = 0.0
        kw_count = len(payload.rankings)

        for item in payload.rankings:
            ranking_model = CompetitorKeywordRankingModel(
                organization_id=organization_id,
                competitor_id=competitor_id,
                keyword=item.keyword.strip().lower(),
                position=item.position,
                search_volume=item.search_volume,
                difficulty=item.difficulty,
                url=item.url,
                time_bucket=item.time_bucket,
                source=item.source,
                confidence=item.confidence,
            )
            entities.append(ranking_model)

            total_vol += item.search_volume
            total_pos += item.position

            # Mirror to normalized metric observations
            obs = SEOMetricObservationModel(
                organization_id=organization_id,
                entity_type="keyword",
                entity_id=f"{comp.domain}:{item.keyword.strip().lower()}",
                metric="position",
                value=item.position,
                time_bucket=item.time_bucket,
                source=item.source,
                confidence=item.confidence,
                dimensions={"domain": comp.domain, "competitor_id": str(competitor_id)},
            )
            observations.append(obs)

        saved = await self.repository.save_keyword_rankings(entities)
        if observations:
            await self.seo_repository.save_metric_observations(observations)

        # Update competitor metrics summary
        if kw_count > 0:
            avg_pos = round(total_pos / kw_count, 2)
            est_traffic = sum(
                round(
                    item.search_volume
                    * (
                        0.32
                        if item.position <= 1
                        else (
                            0.16
                            if item.position <= 2
                            else (
                                0.10
                                if item.position <= 3
                                else (0.05 if item.position <= 10 else 0.01)
                            )
                        )
                    ),
                    1,
                )
                for item in payload.rankings
            )
            # Only metrics derived from the supplied rankings (plus any
            # previously recorded authority_score) -- no invented values.
            summary: dict[str, Any] = {
                "organic_keywords_count": kw_count,
                "average_position": avg_pos,
                "estimated_monthly_traffic": est_traffic,
                "last_updated_at": datetime.now(UTC).isoformat(),
            }
            if comp.metrics_summary and comp.metrics_summary.get("authority_score") is not None:
                summary["authority_score"] = comp.metrics_summary["authority_score"]
            comp.metrics_summary = summary
            await self.session.flush()

        return [CompetitorKeywordRankingResponse.model_validate(r) for r in saved]

    async def list_competitor_rankings(
        self,
        organization_id: UUID,
        competitor_id: UUID,
        keyword: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[CompetitorKeywordRankingResponse], int]:
        items, total = await self.repository.list_keyword_rankings_for_competitor(
            organization_id, competitor_id, keyword=keyword, limit=limit, offset=offset
        )
        return [CompetitorKeywordRankingResponse.model_validate(r) for r in items], total

    # =========================================================================
    # Keyword Gap Analysis
    # =========================================================================

    async def analyze_keyword_gaps(
        self,
        organization_id: UUID,
        competitor_ids: list[UUID] | None = None,
        min_search_volume: int = 0,
        max_difficulty: float = 100.0,
    ) -> KeywordGapAnalysisResponse:
        # 1. Fetch competitors
        all_comps, _ = await self.repository.list_competitors(organization_id, limit=100)
        target_comps = [c for c in all_comps if not competitor_ids or c.id in competitor_ids]
        target_comp_ids = [c.id for c in target_comps]
        comp_map = {c.id: c.domain for c in target_comps}

        # 2. Fetch competitor rankings
        comp_rankings = await self.repository.get_rankings_for_competitors(
            organization_id, target_comp_ids
        )

        # 3. Fetch organization's own keyword observations (from GSC queries in SEOMetricObservationModel)
        org_obs, _ = await self.seo_repository.list_metric_observations(
            organization_id=organization_id,
            entity_type="query",
            metric="position",
            limit=500,
        )
        org_rankings: dict[str, float] = {}
        for o in org_obs:
            kw = o.entity_id.strip().lower()
            org_rankings[kw] = o.value

        # Real GSC impressions per query: the only honest "volume" we
        # have for org-only keywords (difficulty stays unknown).
        org_impressions: dict[str, float] = {}
        imp_obs, _ = await self.seo_repository.list_metric_observations(
            organization_id=organization_id,
            entity_type="query",
            metric="impressions",
            limit=500,
        )
        for o in imp_obs:
            kw = o.entity_id.strip().lower()
            org_impressions[kw] = org_impressions.get(kw, 0.0) + o.value

        # 4. Group all keywords
        keyword_data: dict[str, dict[str, Any]] = {}

        for r in comp_rankings:
            kw = r.keyword.strip().lower()
            if r.search_volume < min_search_volume or r.difficulty > max_difficulty:
                continue
            if kw not in keyword_data:
                keyword_data[kw] = {
                    "search_volume": r.search_volume,
                    "difficulty": r.difficulty,
                    "volume_source": "competitor_rankings",
                    "competitor_positions": {},
                }
            keyword_data[kw]["competitor_positions"][
                comp_map.get(r.competitor_id, str(r.competitor_id))
            ] = r.position
            if r.search_volume > keyword_data[kw]["search_volume"]:
                keyword_data[kw]["search_volume"] = r.search_volume

        # Include org keywords that competitors might not rank for.
        # Volume = real GSC impressions when synced, else unknown (None);
        # difficulty is unknown without a keyword data source. No
        # fabricated baseline values.
        for kw, _pos in org_rankings.items():
            if kw not in keyword_data:
                impressions = org_impressions.get(kw)
                keyword_data[kw] = {
                    "search_volume": int(impressions) if impressions is not None else None,
                    "difficulty": None,
                    "volume_source": "gsc_impressions" if impressions is not None else None,
                    "competitor_positions": {},
                }

        # 5. Evaluate gaps
        gap_items: list[KeywordGapItem] = []
        missing_count = 0
        weak_count = 0
        strong_count = 0
        shared_count = 0
        top_opps = 0

        for kw, d in keyword_data.items():
            org_pos = org_rankings.get(kw)
            comp_positions = d["competitor_positions"]
            best_comp_pos = min(comp_positions.values()) if comp_positions else None

            if org_pos is None and best_comp_pos is not None:
                gap_type = "missing_keywords"
                missing_count += 1
                pos_factor = max(1.0, (100.0 - best_comp_pos) / 10.0)
            elif org_pos is not None and best_comp_pos is not None:
                if org_pos > best_comp_pos + 1.0:
                    gap_type = "weak_keywords"
                    weak_count += 1
                    pos_factor = (org_pos - best_comp_pos) / 5.0
                elif best_comp_pos > org_pos + 1.0:
                    gap_type = "strong_keywords"
                    strong_count += 1
                    pos_factor = 0.5
                else:
                    gap_type = "shared_keywords"
                    shared_count += 1
                    pos_factor = 1.0
            elif org_pos is not None and best_comp_pos is None:
                gap_type = "strong_keywords"
                strong_count += 1
                pos_factor = 0.2
            else:
                continue

            vol = d["search_volume"]
            diff = d["difficulty"]
            opp_score = (
                round((vol / 100.0) * (1.0 - (diff / 100.0)) * pos_factor, 2)
                if vol is not None and diff is not None
                else None
            )
            if opp_score is not None and opp_score >= 10.0:
                top_opps += 1

            gap_items.append(
                KeywordGapItem(
                    keyword=kw,
                    search_volume=vol,
                    difficulty=diff,
                    volume_source=d.get("volume_source"),
                    org_position=org_pos,
                    competitor_positions=comp_positions,
                    best_competitor_position=best_comp_pos,
                    gap_type=gap_type,
                    opportunity_score=opp_score,
                )
            )

        gap_items.sort(key=lambda x: x.opportunity_score or 0.0, reverse=True)

        return KeywordGapAnalysisResponse(
            summary=KeywordGapSummary(
                total_keywords_analyzed=len(gap_items),
                missing_count=missing_count,
                weak_count=weak_count,
                strong_count=strong_count,
                shared_count=shared_count,
                top_opportunities_count=top_opps,
            ),
            gaps=gap_items,
        )

    # =========================================================================
    # Content Gap Analysis
    # =========================================================================

    async def analyze_content_gaps(
        self,
        organization_id: UUID,
        competitor_id: UUID,
        org_site_id: UUID | None = None,
    ) -> ContentGapAnalysisResponse:
        comp = await self.repository.get_competitor(organization_id, competitor_id)
        if not comp:
            raise ValueError("Competitor not found")

        # Fetch competitor crawled pages if available
        comp_pages: list[Any] = []
        if comp.latest_crawl_id:
            comp_pages = await self.seo_repository.get_all_pages_for_crawl(
                organization_id, comp.latest_crawl_id
            )

        # Fetch org crawled pages
        org_pages: list[Any] = []
        if org_site_id:
            site = await self.seo_repository.get_site(organization_id, org_site_id)
            if site and site.default_crawl_id:
                org_pages = await self.seo_repository.get_all_pages_for_crawl(
                    organization_id, site.default_crawl_id
                )

        org_slugs = {
            re.sub(r"[^a-zA-Z0-9]+", " ", urlparse(p.url).path.strip("/")).strip().lower()
            for p in org_pages
        }

        content_gaps: list[ContentGapItem] = []

        if comp_pages:
            for p in comp_pages:
                slug = (
                    re.sub(r"[^a-zA-Z0-9]+", " ", urlparse(p.url).path.strip("/")).strip().lower()
                )
                if not slug or len(slug) < 3:
                    continue
                if slug not in org_slugs and not any(slug in o or o in slug for o in org_slugs):
                    topic_title = p.title or slug.title()
                    content_gaps.append(
                        ContentGapItem(
                            topic=topic_title,
                            competitor_domains=[comp.domain],
                            competitor_sample_urls=[p.url],
                            estimated_search_potential=None,  # unknown without keyword data
                            gap_severity="high" if p.status_code == 200 else "medium",
                            recommended_action=f"Create a high-quality guide on '{topic_title}' targeting competitor topic cluster",
                        )
                    )
        else:
            # Derive topic gaps from keyword rankings
            comp_rankings, _ = await self.repository.list_keyword_rankings_for_competitor(
                organization_id, competitor_id, limit=50
            )
            for r in comp_rankings:
                if r.position <= 10.0 and r.search_volume >= 200:
                    content_gaps.append(
                        ContentGapItem(
                            topic=r.keyword.title(),
                            competitor_domains=[comp.domain],
                            # Only real recorded URLs; never a guessed slug URL.
                            competitor_sample_urls=[r.url] if r.url else [],
                            estimated_search_potential=r.search_volume,
                            gap_severity="critical" if r.position <= 3.0 else "high",
                            recommended_action=f"Publish target landing page targeting '{r.keyword}' (Competitor ranks #{int(r.position)})",
                        )
                    )

        return ContentGapAnalysisResponse(
            total_gaps_found=len(content_gaps),
            content_gaps=content_gaps[:50],
        )

    # =========================================================================
    # Share of Voice & Benchmarking
    # =========================================================================

    async def calculate_market_share_of_voice(
        self, organization_id: UUID, market_id: UUID
    ) -> MarketShareOfVoiceResponse:
        market = await self.repository.get_market(organization_id, market_id)
        if not market:
            raise ValueError("Market not found")

        target_kws = [k.strip().lower() for k in market.target_keywords]
        comps, _ = await self.repository.list_competitors(organization_id, limit=50)
        comp_map = {str(c.id): c for c in comps}

        def _ctr_weight(pos: float) -> float:
            if pos <= 1.0:
                return 0.32
            if pos <= 2.0:
                return 0.16
            if pos <= 3.0:
                return 0.10
            if pos <= 5.0:
                return 0.06
            if pos <= 10.0:
                return 0.03
            return 0.01

        org_obs, _ = await self.seo_repository.list_metric_observations(
            organization_id=organization_id,
            entity_type="query",
            metric="position",
            limit=500,
        )
        org_positions = {o.entity_id.strip().lower(): o.value for o in org_obs}
        imp_obs, _ = await self.seo_repository.list_metric_observations(
            organization_id=organization_id,
            entity_type="query",
            metric="impressions",
            limit=500,
        )
        org_impressions: dict[str, float] = {}
        for o in imp_obs:
            kw = o.entity_id.strip().lower()
            org_impressions[kw] = org_impressions.get(kw, 0.0) + o.value

        org_vis = 0.0
        org_ranked_kws = 0
        for kw in target_kws:
            if kw in org_positions:
                # Visibility weighted by real GSC impressions; unknown
                # impressions contribute 0, not an invented volume.
                org_vis += _ctr_weight(org_positions[kw]) * org_impressions.get(kw, 0.0)
                org_ranked_kws += 1

        all_comp_rankings = await self.repository.get_rankings_for_competitors(organization_id)
        comp_vis_map: dict[str, float] = {}
        comp_ranked_kws: dict[str, int] = {}

        for r in all_comp_rankings:
            cid = str(r.competitor_id)
            kw = r.keyword.strip().lower()
            if kw in target_kws or not target_kws:
                # Unknown search volume contributes 0, not an invented 100.
                comp_vis_map[cid] = comp_vis_map.get(cid, 0.0) + _ctr_weight(r.position) * (
                    r.search_volume or 0
                )
                comp_ranked_kws[cid] = comp_ranked_kws.get(cid, 0) + 1

        total_market_vis = org_vis + sum(comp_vis_map.values())
        if total_market_vis == 0.0:
            total_market_vis = 1.0

        domains: list[ShareOfVoiceItem] = [
            ShareOfVoiceItem(
                domain=None,
                is_organization=True,
                competitor_id=None,
                total_keywords_ranked=org_ranked_kws,
                visibility_score=round(org_vis, 2),
                share_of_voice_pct=round((org_vis / total_market_vis) * 100.0, 1),
            )
        ]

        for cid, c in comp_map.items():
            vis = comp_vis_map.get(cid, 0.0)
            domains.append(
                ShareOfVoiceItem(
                    domain=c.domain,
                    is_organization=False,
                    competitor_id=c.id,
                    total_keywords_ranked=comp_ranked_kws.get(cid, 0),
                    visibility_score=round(vis, 2),
                    share_of_voice_pct=round((vis / total_market_vis) * 100.0, 1),
                )
            )

        domains.sort(key=lambda x: x.share_of_voice_pct, reverse=True)

        return MarketShareOfVoiceResponse(
            market_id=market.id,
            market_name=market.name,
            market_key=market.market_key,
            keywords_count=len(target_kws),
            domains=domains,
        )

    async def get_competitor_benchmark(
        self, organization_id: UUID, site_id: UUID | None = None
    ) -> CompetitorBenchmarkResponse:
        org_domain: str | None = None
        org_perf = None
        org_crawl = None

        if site_id:
            site = await self.seo_repository.get_site(organization_id, site_id)
            if site:
                org_domain = site.site_url
                if site.default_crawl_id:
                    org_crawl = await self.seo_repository.get_crawl(
                        organization_id, site.default_crawl_id
                    )
                org_perf = await self.seo_service.get_site_performance(organization_id, site_id)

        # Unmeasured metrics stay None (unavailable); nothing here is
        # filled in with a plausible-looking default.
        org_traffic = None
        if org_perf is not None and org_perf.summary.get("total_clicks") is not None:
            org_traffic = float(org_perf.summary["total_clicks"])
        items: list[CompetitorBenchmarkItem] = [
            CompetitorBenchmarkItem(
                domain=org_domain,
                name="Your Site",
                is_organization=True,
                competitor_id=None,
                seo_technical_score=org_crawl.seo_score if org_crawl else None,
                average_response_time_ms=None,
                total_indexed_pages=org_crawl.total_pages_indexable if org_crawl else None,
                total_organic_keywords=None,
                estimated_monthly_traffic=org_traffic,
                average_position=None,
                authority_score=None,
            )
        ]

        comps, _ = await self.repository.list_competitors(organization_id, limit=50)
        for c in comps:
            summary = c.metrics_summary or {}
            traffic = summary.get("estimated_monthly_traffic")
            items.append(
                CompetitorBenchmarkItem(
                    domain=c.domain,
                    name=c.name,
                    is_organization=False,
                    competitor_id=c.id,
                    seo_technical_score=summary.get("seo_technical_score"),
                    average_response_time_ms=summary.get("average_response_time_ms"),
                    total_indexed_pages=summary.get("total_indexed_pages"),
                    total_organic_keywords=summary.get("organic_keywords_count"),
                    estimated_monthly_traffic=(float(traffic) if traffic is not None else None),
                    average_position=summary.get("average_position"),
                    authority_score=summary.get("authority_score"),
                )
            )

        return CompetitorBenchmarkResponse(
            organization_domain=org_domain,
            benchmark_items=items,
        )

    # =========================================================================
    # Market Signals Detection & Listing
    # =========================================================================

    async def detect_market_signals(
        self, organization_id: UUID, payload: DetectSignalsRequest | None = None
    ) -> list[MarketSignalResponse]:
        created_signals: list[MarketSignalModel] = []
        now = datetime.now(UTC).replace(tzinfo=None)

        # 1. Analyze keyword gaps for high-opportunity threats
        gaps_resp = await self.analyze_keyword_gaps(organization_id)
        for gap in gaps_resp.gaps[:5]:
            if gap.gap_type == "missing_keywords" and (gap.opportunity_score or 0.0) >= 10.0:
                sig = MarketSignalModel(
                    organization_id=organization_id,
                    market_id=payload.market_id if payload else None,
                    signal_type="new_ranking_threat",
                    title=f"High Opportunity Keyword Missing: '{gap.keyword}'",
                    description=(
                        f"Competitors hold strong rankings (best #{int(gap.best_competitor_position or 1)}) "
                        f"for '{gap.keyword}'"
                        + (
                            f" with search volume {gap.search_volume}."
                            if gap.search_volume is not None
                            else " (search volume unknown)."
                        )
                    ),
                    severity="high",
                    entity_type="keyword",
                    entity_id=gap.keyword,
                    data={
                        "search_volume": gap.search_volume,
                        "difficulty": gap.difficulty,
                        "best_competitor_position": gap.best_competitor_position,
                        "competitor_positions": gap.competitor_positions,
                        "opportunity_score": gap.opportunity_score,
                    },
                    detected_at=now,
                )
                created = await self.repository.save_market_signal(sig)
                created_signals.append(created)

        # 2. Check competitor technical shifts or rankings volume
        comps, _ = await self.repository.list_competitors(organization_id, limit=20)
        for c in comps:
            summary = c.metrics_summary or {}
            kw_count = summary.get("organic_keywords_count", 0)
            if kw_count > 50:
                sig = MarketSignalModel(
                    organization_id=organization_id,
                    market_id=payload.market_id if payload else None,
                    signal_type="competitor_tech_shift",
                    title=f"Competitor Keyword Surge: {c.name}",
                    description=(
                        f"{c.name} ({c.domain}) now ranks for {kw_count} organic search terms"
                        + (
                            f" with estimated traffic of {summary['estimated_monthly_traffic']}."
                            if summary.get("estimated_monthly_traffic") is not None
                            else "."
                        )
                    ),
                    severity="medium",
                    entity_type="competitor",
                    entity_id=str(c.id),
                    data={"domain": c.domain, "metrics_summary": summary},
                    detected_at=now,
                )
                created = await self.repository.save_market_signal(sig)
                created_signals.append(created)

        return [MarketSignalResponse.model_validate(s) for s in created_signals]

    async def list_market_signals(
        self,
        organization_id: UUID,
        market_id: UUID | None = None,
        signal_type: str | None = None,
        severity: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> MarketSignalListResponse:
        items, total = await self.repository.list_market_signals(
            organization_id=organization_id,
            market_id=market_id,
            signal_type=signal_type,
            severity=severity,
            limit=limit,
            offset=offset,
        )
        return MarketSignalListResponse(
            items=[MarketSignalResponse.model_validate(s) for s in items],
            total=total,
        )
