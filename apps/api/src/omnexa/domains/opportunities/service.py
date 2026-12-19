"""Daily Opportunity Engine service layer (Phase 22)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.opportunities.harvester import FindingHarvester
from omnexa.domains.opportunities.models import OpportunityModel
from omnexa.domains.opportunities.repository import OpportunityRepository
from omnexa.domains.opportunities.schemas import (
    DailyBriefItem,
    DailyBriefResponse,
    OpportunityCreate,
    OpportunityDecayResponse,
    OpportunityDecisionCreate,
    OpportunityDecisionResponse,
    OpportunityGenerateRequest,
    OpportunityGenerateResponse,
    OpportunityListResponse,
    OpportunityOutcomeCreate,
    OpportunityOutcomeResponse,
    OpportunityResponse,
    OpportunityUpdate,
)
from omnexa.domains.opportunities.scoring import (
    calculate_composite_score,
    evaluate_soundness_flags,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class OpportunityService:
    """Service layer for Daily Opportunity Engine."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = OpportunityRepository(session)
        self.harvester = FindingHarvester(session)

    async def generate_opportunities(
        self,
        organization_id: UUID,
        request: OpportunityGenerateRequest,
    ) -> OpportunityGenerateResponse:
        """Harvest findings across domains, score deterministically, and persist candidate opportunities."""
        candidates = await self.harvester.harvest_all(organization_id, request.lookback_days)

        created_count = 0
        updated_count = 0
        total_generated = 0
        discarded_no_evidence = 0

        for dedupe_key, cdata in candidates.items():
            if not cdata["evidences"]:
                discarded_no_evidence += 1
                continue

            if request.kinds and cdata["kind"] not in request.kinds:
                continue

            if cdata["confidence_score"] < request.min_confidence:
                continue

            composite, breakdown = calculate_composite_score(
                effort=cdata["effort_score"],
                impact=cdata["impact_score"],
                urgency=cdata["urgency_score"],
                commercial=cdata["commercial_score"],
                competition=cdata["competition_score"],
                relevance=cdata["relevance_score"],
                confidence=cdata["confidence_score"],
            )

            flags = evaluate_soundness_flags(
                evidence_count=len(cdata["evidences"]),
                effort=cdata["effort_score"],
                impact=cdata["impact_score"],
                urgency=cdata["urgency_score"],
                confidence=cdata["confidence_score"],
            )

            existing = await self.repository.get_opportunity_by_dedupe(organization_id, dedupe_key)
            if existing is not None:
                existing.title = cdata["title"]
                existing.rationale = cdata["rationale"]
                existing.affected_entities = cdata["affected_entities"]
                existing.effort_score = cdata["effort_score"]
                existing.impact_score = cdata["impact_score"]
                existing.urgency_score = cdata["urgency_score"]
                existing.commercial_score = cdata["commercial_score"]
                existing.competition_score = cdata["competition_score"]
                existing.relevance_score = cdata["relevance_score"]
                existing.confidence_score = cdata["confidence_score"]
                existing.composite_score = composite
                existing.score_breakdown = breakdown
                existing.soundness_flags = flags
                existing.scoring_version = request.scoring_version
                existing.expires_at = cdata["expires_at"]

                existing_evs = {
                    (e.source_domain, e.finding_type, e.source_id) for e in existing.evidences
                }
                for ev in cdata["evidences"]:
                    if (
                        ev["source_domain"],
                        ev["finding_type"],
                        ev["source_id"],
                    ) not in existing_evs:
                        await self.repository.add_evidence(
                            organization_id=organization_id,
                            opportunity_id=existing.id,
                            source_domain=ev["source_domain"],
                            finding_type=ev["finding_type"],
                            source_id=ev["source_id"],
                            metrics=ev["metrics"],
                        )
                updated_count += 1
            else:
                opp = await self.repository.create_opportunity(
                    organization_id=organization_id,
                    kind=cdata["kind"],
                    title=cdata["title"],
                    rationale=cdata["rationale"],
                    dedupe_key=dedupe_key,
                    affected_entities=cdata["affected_entities"],
                    effort_score=cdata["effort_score"],
                    impact_score=cdata["impact_score"],
                    urgency_score=cdata["urgency_score"],
                    commercial_score=cdata["commercial_score"],
                    competition_score=cdata["competition_score"],
                    relevance_score=cdata["relevance_score"],
                    confidence_score=cdata["confidence_score"],
                    composite_score=composite,
                    score_breakdown=breakdown,
                    soundness_flags=flags,
                    scoring_version=request.scoring_version,
                    expires_at=cdata["expires_at"],
                )
                for ev in cdata["evidences"]:
                    await self.repository.add_evidence(
                        organization_id=organization_id,
                        opportunity_id=opp.id,
                        source_domain=ev["source_domain"],
                        finding_type=ev["finding_type"],
                        source_id=ev["source_id"],
                        metrics=ev["metrics"],
                    )
                created_count += 1

            total_generated += 1

        return OpportunityGenerateResponse(
            total_generated=total_generated,
            created_count=created_count,
            updated_count=updated_count,
            discarded_no_evidence_count=discarded_no_evidence,
            scoring_version=request.scoring_version,
            harvest_errors=list(self.harvester.errors),
        )

    async def get_or_compile_daily_brief(
        self,
        organization_id: UUID,
        brief_date: str | None = None,
        limit: int = 5,
        force_refresh: bool = False,
    ) -> DailyBriefResponse:
        """Compile or retrieve the deterministic Daily Brief for an organization."""
        date_str = brief_date or _utcnow().strftime("%Y-%m-%d")

        if not force_refresh:
            existing = await self.repository.get_daily_brief(organization_id, date_str)
            if existing is not None:
                items: list[DailyBriefItem] = []
                for idx, raw_item in enumerate(existing.top_items, start=1):
                    opp_model = await self.repository.get_opportunity(
                        organization_id, UUID(raw_item["opportunity_id"])
                    )
                    if opp_model:
                        opp_resp = self._to_opportunity_response(opp_model)
                        items.append(
                            DailyBriefItem(
                                opportunity=opp_resp,
                                rank=idx,
                                priority_reason=raw_item.get(
                                    "priority_reason", "Ranked by composite impact score"
                                ),
                            )
                        )
                return DailyBriefResponse(
                    id=existing.id,
                    organization_id=existing.organization_id,
                    brief_date=existing.brief_date,
                    scoring_version=existing.scoring_version,
                    total_candidates_evaluated=existing.total_candidates_evaluated,
                    suppressed_count=existing.suppressed_count,
                    items=items,
                    summary=existing.summary,
                    metadata_json=existing.metadata_json,
                    created_at=existing.created_at,
                )

        candidates = await self.repository.get_active_candidates(organization_id)
        now = _utcnow()
        active_valid: list[OpportunityModel] = [
            c for c in candidates if (c.expires_at is None or c.expires_at > now)
        ]

        active_valid.sort(
            key=lambda c: (
                c.composite_score,
                c.confidence_score,
                c.urgency_score,
                c.impact_score,
                str(c.id),
            ),
            reverse=True,
        )

        top_candidates = active_valid[:limit]
        total_eval = len(active_valid)
        suppressed = max(0, total_eval - len(top_candidates))

        top_items_json: list[dict[str, Any]] = []
        brief_items: list[DailyBriefItem] = []

        for rank, cand in enumerate(top_candidates, start=1):
            if cand.urgency_score >= 80.0:
                priority = "High urgency: immediate action recommended"
            elif cand.commercial_score >= 70.0:
                priority = "High commercial upside"
            elif cand.effort_score <= 30.0:
                priority = "High leverage quick win (low effort)"
            else:
                priority = (
                    f"Ranked #{rank} by composite intelligence score ({cand.composite_score})"
                )

            cand.status = "briefed"
            opp_resp = self._to_opportunity_response(cand)
            brief_items.append(
                DailyBriefItem(
                    opportunity=opp_resp,
                    rank=rank,
                    priority_reason=priority,
                )
            )
            top_items_json.append(
                {
                    "opportunity_id": str(cand.id),
                    "rank": rank,
                    "composite_score": cand.composite_score,
                    "priority_reason": priority,
                    "title": cand.title,
                    "kind": cand.kind,
                }
            )

        summary = (
            f"Daily Brief for {date_str}: {len(top_candidates)} high-priority action(s) recommended "
            f"from {total_eval} evaluated candidate(s) ({suppressed} suppressed)."
        )

        saved = await self.repository.save_daily_brief(
            organization_id=organization_id,
            brief_date=date_str,
            scoring_version="v1.0.0",
            total_candidates_evaluated=total_eval,
            suppressed_count=suppressed,
            top_items=top_items_json,
            summary=summary,
            metadata_json={"top_k_cap": limit},
        )

        return DailyBriefResponse(
            id=saved.id,
            organization_id=saved.organization_id,
            brief_date=saved.brief_date,
            scoring_version=saved.scoring_version,
            total_candidates_evaluated=saved.total_candidates_evaluated,
            suppressed_count=saved.suppressed_count,
            items=brief_items,
            summary=saved.summary,
            metadata_json=saved.metadata_json,
            created_at=saved.created_at,
        )

    async def record_decision(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        request: OpportunityDecisionCreate,
        actor_user_id: UUID | None = None,
    ) -> OpportunityDecisionResponse:
        opp = await self.repository.get_opportunity(organization_id, opportunity_id)
        if not opp:
            raise ValueError(f"Opportunity {opportunity_id} not found")

        decision_type = request.decision.lower().strip()
        if decision_type not in ("approve", "dismiss", "defer"):
            raise ValueError(
                f"Invalid decision {decision_type}. Must be approve, dismiss, or defer."
            )

        if decision_type == "approve":
            opp.status = "approved"
        elif decision_type == "dismiss":
            opp.status = "dismissed"
        elif decision_type == "defer":
            opp.status = "deferred"

        record = await self.repository.create_decision(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            decision=decision_type,
            decided_by=actor_user_id,
            reason=request.reason,
            metadata_json=request.metadata,
        )
        return OpportunityDecisionResponse.model_validate(record)

    async def record_outcome(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        request: OpportunityOutcomeCreate,
    ) -> OpportunityOutcomeResponse:
        opp = await self.repository.get_opportunity(organization_id, opportunity_id)
        if not opp:
            raise ValueError(f"Opportunity {opportunity_id} not found")

        opp.status = "actioned"

        record = await self.repository.create_outcome(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            target_metric=request.target_metric,
            baseline_value=request.baseline_value,
            measured_value=request.measured_value,
            measurement_window_days=request.measurement_window_days,
            notes=request.notes,
            metadata_json=request.metadata,
        )
        return OpportunityOutcomeResponse.model_validate(record)

    async def decay_and_expire(
        self,
        organization_id: UUID,
        decay_factor: float = 0.95,
        staleness_threshold_days: int = 30,
    ) -> OpportunityDecayResponse:
        """Apply exponential decay to time-sensitive scores and retire stale opportunities."""
        candidates = await self.repository.get_active_candidates(organization_id)
        now = _utcnow()
        staleness_cutoff = now - timedelta(days=staleness_threshold_days)

        decayed_count = 0
        expired_count = 0

        for cand in candidates:
            if cand.expires_at and cand.expires_at <= now:
                cand.status = "expired"
                expired_count += 1
                continue

            newest_ev = max([e.observed_at for e in cand.evidences], default=cand.created_at)
            if newest_ev < staleness_cutoff:
                cand.status = "expired"
                expired_count += 1
                continue

            cand.urgency_score = round(cand.urgency_score * decay_factor, 2)
            cand.impact_score = round(cand.impact_score * decay_factor, 2)

            comp, breakdown = calculate_composite_score(
                effort=cand.effort_score,
                impact=cand.impact_score,
                urgency=cand.urgency_score,
                commercial=cand.commercial_score,
                competition=cand.competition_score,
                relevance=cand.relevance_score,
                confidence=cand.confidence_score,
            )
            cand.composite_score = comp
            cand.score_breakdown = breakdown

            if comp < 5.0:
                cand.status = "expired"
                expired_count += 1
            else:
                decayed_count += 1

        return OpportunityDecayResponse(
            evaluated_count=len(candidates),
            decayed_count=decayed_count,
            expired_count=expired_count,
        )

    # =========================================================================
    # Opportunity CRUD & Queries
    # =========================================================================

    async def create_opportunity(
        self, organization_id: UUID, request: OpportunityCreate
    ) -> OpportunityResponse:
        if not request.evidence:
            raise ValueError("An opportunity must carry at least one evidence item.")

        dedupe_key = (
            request.dedupe_key or f"manual:{request.kind}:{_utcnow().strftime('%Y%m%d%H%M%S')}"
        )

        composite, breakdown = calculate_composite_score(
            effort=request.effort_score,
            impact=request.impact_score,
            urgency=request.urgency_score,
            commercial=request.commercial_score,
            competition=request.competition_score,
            relevance=request.relevance_score,
            confidence=request.confidence_score,
        )
        flags = evaluate_soundness_flags(
            evidence_count=len(request.evidence),
            effort=request.effort_score,
            impact=request.impact_score,
            urgency=request.urgency_score,
            confidence=request.confidence_score,
        )

        opp = await self.repository.create_opportunity(
            organization_id=organization_id,
            kind=request.kind,
            title=request.title,
            rationale=request.rationale,
            dedupe_key=dedupe_key,
            affected_entities=request.affected_entities,
            effort_score=request.effort_score,
            impact_score=request.impact_score,
            urgency_score=request.urgency_score,
            commercial_score=request.commercial_score,
            competition_score=request.competition_score,
            relevance_score=request.relevance_score,
            confidence_score=request.confidence_score,
            composite_score=composite,
            score_breakdown=breakdown,
            soundness_flags=flags,
            expires_at=request.expires_at,
        )

        for ev in request.evidence:
            await self.repository.add_evidence(
                organization_id=organization_id,
                opportunity_id=opp.id,
                source_domain=ev.source_domain,
                finding_type=ev.finding_type,
                source_id=ev.source_id,
                time_bucket=ev.time_bucket,
                metrics=ev.metrics,
                observed_at=ev.observed_at,
            )

        full_opp = await self.repository.get_opportunity(organization_id, opp.id)
        if not full_opp:
            raise ValueError("Failed to retrieve created opportunity")
        return self._to_opportunity_response(full_opp)

    async def get_opportunity(
        self, organization_id: UUID, opportunity_id: UUID
    ) -> OpportunityResponse | None:
        opp = await self.repository.get_opportunity(organization_id, opportunity_id)
        if not opp:
            return None
        return self._to_opportunity_response(opp)

    async def update_opportunity(
        self, organization_id: UUID, opportunity_id: UUID, request: OpportunityUpdate
    ) -> OpportunityResponse:
        opp = await self.repository.get_opportunity(organization_id, opportunity_id)
        if not opp:
            raise ValueError(f"Opportunity {opportunity_id} not found")

        if request.title is not None:
            opp.title = request.title
        if request.rationale is not None:
            opp.rationale = request.rationale
        if request.status is not None:
            opp.status = request.status
        if request.affected_entities is not None:
            opp.affected_entities = request.affected_entities
        if request.effort_score is not None:
            opp.effort_score = request.effort_score
        if request.impact_score is not None:
            opp.impact_score = request.impact_score
        if request.urgency_score is not None:
            opp.urgency_score = request.urgency_score
        if request.commercial_score is not None:
            opp.commercial_score = request.commercial_score
        if request.competition_score is not None:
            opp.competition_score = request.competition_score
        if request.relevance_score is not None:
            opp.relevance_score = request.relevance_score
        if request.confidence_score is not None:
            opp.confidence_score = request.confidence_score
        if request.expires_at is not None:
            opp.expires_at = request.expires_at

        comp, breakdown = calculate_composite_score(
            effort=opp.effort_score,
            impact=opp.impact_score,
            urgency=opp.urgency_score,
            commercial=opp.commercial_score,
            competition=opp.competition_score,
            relevance=opp.relevance_score,
            confidence=opp.confidence_score,
        )
        opp.composite_score = comp
        opp.score_breakdown = breakdown
        opp.soundness_flags = evaluate_soundness_flags(
            evidence_count=len(opp.evidences),
            effort=opp.effort_score,
            impact=opp.impact_score,
            urgency=opp.urgency_score,
            confidence=opp.confidence_score,
        )
        opp.updated_at = _utcnow()

        return self._to_opportunity_response(opp)

    async def delete_opportunity(self, organization_id: UUID, opportunity_id: UUID) -> bool:
        return await self.repository.delete_opportunity(organization_id, opportunity_id)

    async def list_opportunities(
        self,
        organization_id: UUID,
        status: str | None = None,
        kind: str | None = None,
        min_score: float | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> OpportunityListResponse:
        items, total = await self.repository.list_opportunities(
            organization_id=organization_id,
            status=status,
            kind=kind,
            min_score=min_score,
            page=page,
            limit=limit,
        )
        pages = max(1, (total + limit - 1) // limit)
        return OpportunityListResponse(
            items=[self._to_opportunity_response(i) for i in items],
            total=total,
            page=page,
            limit=limit,
            pages=pages,
        )

    async def list_daily_briefs(
        self, organization_id: UUID, page: int = 1, limit: int = 20
    ) -> tuple[list[DailyBriefResponse], int]:
        briefs, total = await self.repository.list_daily_briefs(
            organization_id=organization_id, page=page, limit=limit
        )
        responses: list[DailyBriefResponse] = []
        for b in briefs:
            responses.append(
                DailyBriefResponse(
                    id=b.id,
                    organization_id=b.organization_id,
                    brief_date=b.brief_date,
                    scoring_version=b.scoring_version,
                    total_candidates_evaluated=b.total_candidates_evaluated,
                    suppressed_count=b.suppressed_count,
                    items=[],
                    summary=b.summary,
                    metadata_json=b.metadata_json,
                    created_at=b.created_at,
                )
            )
        return responses, total

    def _to_opportunity_response(self, model: OpportunityModel) -> OpportunityResponse:
        return OpportunityResponse.model_validate(model)
