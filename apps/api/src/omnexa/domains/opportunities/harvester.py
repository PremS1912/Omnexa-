"""Multi-domain Finding Harvester for Daily Opportunity Engine (Phase 22)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.competitor.service import CompetitorService
from omnexa.domains.seo.service import SEOService
from omnexa.domains.trends.service import TrendService

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class FindingHarvester:
    """Harvests normalized findings from earlier intelligence domains (P18, P20, P21)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        # Per-source failures from the last harvest_all run. A failed
        # source contributes no candidates and is reported here instead
        # of being silently swallowed (which looked like "no findings").
        self.errors: list[str] = []

    async def harvest_all(
        self, organization_id: UUID, lookback_days: int = 30
    ) -> dict[str, dict[str, Any]]:
        """Run all domain finding harvesters and return candidate dictionary."""
        candidates: dict[str, dict[str, Any]] = {}
        self.errors = []
        for source, harvest in (
            ("seo", self._harvest_seo(organization_id, lookback_days, candidates)),
            ("competitor", self._harvest_competitors(organization_id, lookback_days, candidates)),
            ("market", self._harvest_market_signals(organization_id, candidates)),
            ("trends", self._harvest_trends(organization_id, candidates)),
        ):
            try:
                await harvest
            except Exception as exc:
                logger.exception("opportunity harvest failed for source %s", source)
                self.errors.append(f"{source}: {exc}")
        return candidates

    async def _harvest_seo(
        self, organization_id: UUID, lookback_days: int, candidates: dict[str, dict[str, Any]]
    ) -> None:
        seo_service = SEOService(self.session)
        sites, _ = await seo_service.repository.list_sites(organization_id)
        for site in sites:
            try:
                report = await seo_service.get_page_intelligence(organization_id, site.id)
                for page in report.at_risk_pages:
                    dedupe_key = f"seo:at_risk:{site.id}:{page.url}"
                    cand = candidates.setdefault(
                        dedupe_key,
                        {
                            "kind": "seo",
                            "title": f"Protect organic traffic on at-risk page: {page.url}",
                            "rationale": (
                                f"Page receives significant traffic ({int(page.sessions)} sessions) "
                                f"but has {page.critical_issues} critical and {page.high_issues} high-severity SEO issues."
                            ),
                            "affected_entities": [page.url, str(site.id)],
                            "effort_score": min(
                                100.0,
                                20.0 + (page.critical_issues * 15.0) + (page.high_issues * 5.0),
                            ),
                            "impact_score": min(100.0, 50.0 + (page.sessions / 50.0)),
                            "urgency_score": 85.0 if page.critical_issues > 0 else 70.0,
                            "commercial_score": min(100.0, 40.0 + (page.conversions * 10.0)),
                            "competition_score": 30.0,
                            "relevance_score": 85.0,
                            "confidence_score": 0.85 if page.sessions > 0 else 0.60,
                            "evidences": [],
                            "expires_at": _utcnow() + timedelta(days=lookback_days),
                        },
                    )
                    cand["evidences"].append(
                        {
                            "source_domain": "seo",
                            "source_id": str(site.id),
                            "finding_type": "traffic_at_risk",
                            "metrics": {
                                "url": page.url,
                                "sessions": page.sessions,
                                "critical_issues": page.critical_issues,
                                "high_issues": page.high_issues,
                                "conversions": page.conversions,
                            },
                        }
                    )

                for page in report.opportunity_pages:
                    dedupe_key = f"seo:low_ctr:{site.id}:{page.url}"
                    ctr_pct = (
                        (page.clicks / page.impressions * 100.0) if page.impressions > 0 else 0.0
                    )
                    cand = candidates.setdefault(
                        dedupe_key,
                        {
                            "kind": "content",
                            "title": f"Optimize title and snippet to boost CTR on {page.url}",
                            "rationale": (
                                f"Page captures {int(page.impressions)} search impressions with "
                                f"low CTR ({round(ctr_pct, 2)}%). Metadata optimization offers low-effort traffic growth."
                            ),
                            "affected_entities": [page.url, str(site.id)],
                            "effort_score": 25.0,
                            "impact_score": min(100.0, 50.0 + (page.impressions / 200.0)),
                            "urgency_score": 65.0,
                            "commercial_score": 70.0,
                            "competition_score": 45.0,
                            "relevance_score": 90.0,
                            "confidence_score": 0.80,
                            "evidences": [],
                            "expires_at": _utcnow() + timedelta(days=lookback_days),
                        },
                    )
                    cand["evidences"].append(
                        {
                            "source_domain": "seo",
                            "source_id": str(site.id),
                            "finding_type": "low_ctr_high_impression",
                            "metrics": {
                                "url": page.url,
                                "impressions": page.impressions,
                                "clicks": page.clicks,
                                "ctr": round(ctr_pct / 100.0, 4),
                            },
                        }
                    )
            except Exception as exc:
                logger.warning("seo harvest skipped site %s: %s", site.id, exc)
                self.errors.append(f"seo site {site.id}: {exc}")

    async def _harvest_competitors(
        self, organization_id: UUID, lookback_days: int, candidates: dict[str, dict[str, Any]]
    ) -> None:
        competitor_service = CompetitorService(self.session)
        gap_analysis = await competitor_service.analyze_keyword_gaps(organization_id)
        for gap in gap_analysis.gaps:
            # Unknown volume/difficulty stay unknown in rationale/evidence;
            # heuristic scores fall back to neutral and confidence drops.
            vol = gap.search_volume
            diff = gap.difficulty
            if gap.gap_type == "missing_keywords":
                dedupe_key = f"competitor:gap:missing:{gap.keyword.strip().lower()}"
                cand = candidates.setdefault(
                    dedupe_key,
                    {
                        "kind": "content",
                        "title": f'Target missing keyword opportunity: "{gap.keyword}"',
                        "rationale": (
                            f'Competitors hold top positions (rank {gap.best_competitor_position}) for "{gap.keyword}" '
                            + (
                                f"(volume {vol}, difficulty {diff}), "
                                if vol is not None and diff is not None
                                else "(volume/difficulty unknown), "
                            )
                            + "where we have zero search presence."
                        ),
                        "affected_entities": [gap.keyword],
                        "effort_score": min(100.0, 30.0 + ((diff or 50.0) * 0.6)),
                        "impact_score": min(100.0, 40.0 + ((vol or 0) / 200.0)),
                        "urgency_score": 60.0,
                        "commercial_score": min(100.0, 50.0 + ((vol or 0) / 150.0)),
                        "competition_score": min(100.0, float(diff or 50.0)),
                        "relevance_score": 85.0,
                        "confidence_score": 0.75 if vol is not None else 0.5,
                        "evidences": [],
                        "expires_at": _utcnow() + timedelta(days=lookback_days),
                    },
                )
                cand["evidences"].append(
                    {
                        "source_domain": "competitor",
                        "source_id": gap.keyword,
                        "finding_type": "missing_keyword_gap",
                        "metrics": {
                            "keyword": gap.keyword,
                            "volume": gap.search_volume,
                            "difficulty": gap.difficulty,
                            "best_competitor_pos": gap.best_competitor_position,
                            "opportunity_score": gap.opportunity_score,
                        },
                    }
                )
            elif gap.gap_type == "weak_keywords":
                dedupe_key = f"competitor:gap:weak:{gap.keyword.strip().lower()}"
                cand = candidates.setdefault(
                    dedupe_key,
                    {
                        "kind": "seo",
                        "title": f'Strengthen search ranking for weak keyword "{gap.keyword}" (pos {gap.org_position})',
                        "rationale": (
                            f'We rank at position {gap.org_position} for "{gap.keyword}" while competitors hold '
                            f"position {gap.best_competitor_position}. Targeted on-page optimization can boost to page 1."
                        ),
                        "affected_entities": [gap.keyword],
                        "effort_score": min(100.0, 20.0 + ((diff or 50.0) * 0.4)),
                        "impact_score": min(100.0, 50.0 + ((vol or 0) / 250.0)),
                        "urgency_score": 70.0,
                        "commercial_score": min(100.0, 45.0 + ((vol or 0) / 200.0)),
                        "competition_score": min(100.0, float(diff or 50.0)),
                        "relevance_score": 90.0,
                        "confidence_score": 0.80 if vol is not None else 0.55,
                        "evidences": [],
                        "expires_at": _utcnow() + timedelta(days=lookback_days),
                    },
                )
                cand["evidences"].append(
                    {
                        "source_domain": "competitor",
                        "source_id": gap.keyword,
                        "finding_type": "weak_keyword_gap",
                        "metrics": {
                            "keyword": gap.keyword,
                            "volume": gap.search_volume,
                            "difficulty": gap.difficulty,
                            "org_position": gap.org_position,
                            "best_competitor_pos": gap.best_competitor_position,
                            "opportunity_score": gap.opportunity_score,
                        },
                    }
                )

    async def _harvest_market_signals(
        self, organization_id: UUID, candidates: dict[str, dict[str, Any]]
    ) -> None:
        competitor_service = CompetitorService(self.session)
        signals = await competitor_service.detect_market_signals(organization_id)
        for sig in signals:
            dedupe_key = f"market:signal:{sig.entity_id}:{sig.signal_type}"
            cand = candidates.setdefault(
                dedupe_key,
                {
                    "kind": "competitor",
                    "title": f"Respond to competitor movement: {sig.title}",
                    "rationale": f"Market signal detected: {sig.description}.",
                    "affected_entities": [sig.entity_id, sig.entity_type],
                    "effort_score": 40.0,
                    "impact_score": 65.0,
                    "urgency_score": 80.0,
                    "commercial_score": 65.0,
                    "competition_score": 70.0,
                    "relevance_score": 85.0,
                    "confidence_score": 0.75,
                    "evidences": [],
                    "expires_at": _utcnow() + timedelta(days=14),
                },
            )
            cand["evidences"].append(
                {
                    "source_domain": "market",
                    "source_id": str(sig.id),
                    "finding_type": f"competitor_{sig.signal_type}",
                    "metrics": {
                        "signal_id": str(sig.id),
                        "signal_type": sig.signal_type,
                        "title": sig.title,
                        "severity": sig.severity,
                    },
                }
            )

    async def _harvest_trends(
        self, organization_id: UUID, candidates: dict[str, dict[str, Any]]
    ) -> None:
        trend_service = TrendService(self.session)
        radar = await trend_service.get_radar_view(
            organization_id, min_composite_score=20.0, limit=20
        )
        for item in radar.items:
            dedupe_key = f"trend:cluster:{item.cluster_id}"
            cand = candidates.setdefault(
                dedupe_key,
                {
                    "kind": "trend",
                    "title": f'Capitalize on emerging trending topic: "{item.primary_topic}"',
                    "rationale": (
                        f'Trending topic "{item.primary_topic}" in {item.region}/{item.language} has momentum score {item.momentum_score} '
                        f"and composite score {item.composite_score}. Early content capture offers high upside."
                    ),
                    "affected_entities": [item.primary_topic, item.region, item.language],
                    "effort_score": 35.0,
                    "impact_score": min(100.0, 40.0 + (item.momentum_score * 0.6)),
                    "urgency_score": min(100.0, 50.0 + (item.momentum_score * 0.5)),
                    "commercial_score": min(100.0, 30.0 + (item.commercial_intent_score * 0.7)),
                    "competition_score": item.competition_score,
                    "relevance_score": item.market_relevance_score,
                    "confidence_score": item.confidence,
                    "evidences": [],
                    "expires_at": _utcnow() + timedelta(days=14),
                },
            )
            cand["evidences"].append(
                {
                    "source_domain": "trends",
                    "source_id": str(item.cluster_id),
                    "finding_type": "trend_momentum_surge",
                    "metrics": {
                        "cluster_id": str(item.cluster_id),
                        "topic": item.primary_topic,
                        "composite_score": item.composite_score,
                        "momentum_score": item.momentum_score,
                        "region": item.region,
                        "language": item.language,
                    },
                }
            )
