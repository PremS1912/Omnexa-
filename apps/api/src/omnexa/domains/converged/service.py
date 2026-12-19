"""Service layer for Converged Intelligence Layer (Phase 36).

Real signals only: a recommendation is created only for a candidate
opportunity that carries at least one evidence record (the harvested
finding from SEO/competitor/trend/content domains), and never
duplicated while a previous recommendation for the same opportunity
is pending/approved/executed. Run metrics report exactly what was
considered, skipped and why, and which source domains the evidence
came from -- no claimed analysis of domains with no findings.
Execution on approval is honest: a workflow trigger with no matching
workflow, or a workflow run that did not complete, leaves the
recommendation ``approved`` (not ``executed``) with the outcome
recorded in the action payload.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.content.schemas import ContentBriefCreate
from omnexa.domains.content.service import ContentService
from omnexa.domains.converged.exceptions import (
    ConvergedIntelligenceError,
    RecommendationAlreadyDecided,
    RecommendationNotFound,
    RunNotFound,
)
from omnexa.domains.converged.models import (
    ConvergedIntelligenceRunModel,
    ConvergedRecommendationModel,
)
from omnexa.domains.converged.repository import ConvergedIntelligenceRepository
from omnexa.domains.converged.schemas import (
    ConvergedIntelligenceRunRequest,
    ConvergedIntelligenceRunResponse,
    ConvergedRecommendationDecisionRequest,
    ConvergedRecommendationListResponse,
    ConvergedRecommendationResponse,
    ConvergedRunsListResponse,
)
from omnexa.domains.opportunities.schemas import OpportunityGenerateRequest
from omnexa.domains.opportunities.service import OpportunityService
from omnexa.domains.workflows.service import WorkflowService


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ConvergedIntelligenceService:
    """Orchestrates multi-domain data convergence, strategic recommendations, and gated actions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = ConvergedIntelligenceRepository(session)
        self.opportunity_service = OpportunityService(session)
        self.workflow_service = WorkflowService(session)
        self.content_service = ContentService(session)

    async def execute_converged_loop(
        self,
        organization_id: UUID,
        request: ConvergedIntelligenceRunRequest,
        initiated_by_user_id: UUID | None = None,
    ) -> ConvergedIntelligenceRunResponse:
        """Run the end-to-end converged intelligence loop."""
        opp_req = OpportunityGenerateRequest(
            lookback_days=request.lookback_days,
            min_confidence=request.min_confidence,
        )
        opp_res = await self.opportunity_service.generate_opportunities(organization_id, opp_req)

        opp_list = await self.opportunity_service.repository.list_opportunities(
            organization_id=organization_id,
            status="candidate",
            limit=100,
        )
        opportunities = opp_list[0]

        # Real signals only + no duplicates (see module docstring).
        existing_stmt = select(ConvergedRecommendationModel.opportunity_id).where(
            ConvergedRecommendationModel.organization_id == organization_id,
            ConvergedRecommendationModel.status.in_(("pending_approval", "approved", "executed")),
            ConvergedRecommendationModel.opportunity_id.is_not(None),
        )
        already_recommended = set((await self.session.execute(existing_stmt)).scalars().all())
        eligible = []
        skipped_no_evidence = 0
        skipped_duplicate = 0
        evidence_by_source: dict[str, int] = {}
        total_findings = 0
        for opp in opportunities:
            evidences = list(opp.evidences or [])
            if not evidences:
                skipped_no_evidence += 1
                continue
            if opp.id in already_recommended:
                skipped_duplicate += 1
                continue
            eligible.append(opp)
            total_findings += len(evidences)
            for ev in evidences:
                evidence_by_source[ev.source_domain] = (
                    evidence_by_source.get(ev.source_domain, 0) + 1
                )

        # Honest provenance: only domains that actually produced evidence
        # for eligible (non-duplicate, evidence-bearing) opportunities.
        evidence_domains = sorted(evidence_by_source)
        created_recommendations: list[ConvergedRecommendationModel] = []
        sources = ", ".join(sorted(evidence_by_source)) or "none"
        run = ConvergedIntelligenceRunModel(
            organization_id=organization_id,
            initiated_by_user_id=initiated_by_user_id,
            status="completed",
            lookback_days=request.lookback_days,
            total_findings_analyzed=total_findings,
            recommendations_generated=0,
            actions_dispatched=0,
            summary=(
                f"Analyzed {total_findings} evidence findings from "
                f"{len(eligible)} candidate opportunities "
                f"(sources: {sources if evidence_domains else 'none — no source domains (no evidence found)'}); "
                f"skipped {skipped_no_evidence} without evidence and "
                f"{skipped_duplicate} already recommended."
                + (
                    f" Harvest errors: {'; '.join(opp_res.harvest_errors)}."
                    if opp_res.harvest_errors
                    else ""
                )
            ),
            metrics={
                "opportunities_generated": opp_res.created_count,
                "opportunities_updated": opp_res.updated_count,
                "opportunities_harvested": opp_res.total_generated,
                "candidates_considered": len(opportunities),
                "candidates_eligible": len(eligible),
                "skipped_no_evidence": skipped_no_evidence,
                "skipped_duplicate": skipped_duplicate,
                "evidence_by_source_domain": evidence_by_source,
                "lookback_days": request.lookback_days,
                "evidence_domains": evidence_domains,
                "harvest_errors": opp_res.harvest_errors,
            },
        )
        await self.repository.create_run(run)

        for opp in eligible:
            pillar = "Strategic Intelligence"
            action_type = "workflow_trigger"
            action_payload: dict[str, Any] = {}

            if opp.kind == "seo":
                pillar = "Search Engine Optimization"
                action_type = "workflow_trigger"
                action_payload = {
                    "event_name": "seo.critical_issue.detected",
                    "payload": {
                        "opportunity_id": str(opp.id),
                        "title": opp.title,
                        "affected_entities": opp.affected_entities,
                        "impact_score": opp.impact_score,
                    },
                }
            elif opp.kind == "content":
                pillar = "Content & Market Acquisition"
                action_type = "content_brief_generation"
                action_payload = {
                    "topic": opp.title,
                    "target_audience": "Growth-oriented B2B Professionals",
                    "objective": opp.rationale,
                    "primary_keyword": opp.affected_entities[0]
                    if opp.affected_entities
                    else opp.title,
                }
            elif opp.kind == "competitor":
                pillar = "Competitive Defense"
                action_type = "workflow_trigger"
                action_payload = {
                    "event_name": "competitor.gap.detected",
                    "payload": {
                        "opportunity_id": str(opp.id),
                        "title": opp.title,
                        "rationale": opp.rationale,
                    },
                }
            elif opp.kind == "commercial":
                pillar = "Commercial Revenue Growth"
                action_type = "workflow_trigger"
                action_payload = {
                    "event_name": "commercial.opportunity.surfaced",
                    "payload": {
                        "opportunity_id": str(opp.id),
                        "title": opp.title,
                    },
                }

            evidence_links = [
                {
                    "source_domain": ev.source_domain,
                    "source_id": ev.source_id,
                    "finding_type": ev.finding_type,
                    "metrics": ev.metrics,
                }
                for ev in opp.evidences
            ]

            rec = ConvergedRecommendationModel(
                organization_id=organization_id,
                run_id=run.id,
                opportunity_id=opp.id,
                title=f"Strategic Action: {opp.title}",
                strategic_pillar=pillar,
                summary=f"Prioritized recommendation derived from {len(evidence_links)} evidence findings.",
                rationale=opp.rationale,
                action_type=action_type,
                action_payload=action_payload,
                status="pending_approval",
                impact_score=opp.impact_score,
                effort_score=opp.effort_score,
                confidence_score=opp.confidence_score,
                composite_score=opp.composite_score,
                evidence_links=evidence_links,
                requires_approval=True,
            )
            created_rec = await self.repository.create_recommendation(rec)
            created_recommendations.append(created_rec)

        run.recommendations_generated = len(created_recommendations)
        await self.session.commit()

        refreshed_run = await self.repository.get_run(organization_id, run.id)
        if not refreshed_run:
            raise RunNotFound(run.id)

        return self._to_run_response(refreshed_run)

    async def decide_recommendation(
        self,
        organization_id: UUID,
        recommendation_id: UUID,
        request: ConvergedRecommendationDecisionRequest,
        decided_by_user_id: UUID | None = None,
    ) -> ConvergedRecommendationResponse:
        """Approve or reject a strategic recommendation."""
        rec = await self.repository.get_recommendation(organization_id, recommendation_id)
        if not rec:
            raise RecommendationNotFound(recommendation_id)

        if rec.status != "pending_approval":
            raise RecommendationAlreadyDecided(recommendation_id, rec.status)

        if request.decision == "reject":
            rec.status = "rejected"
            rec.approved_by_user_id = decided_by_user_id
            rec.approved_at = _utcnow()
            await self.session.commit()
            return self._to_rec_response(rec)

        rec.status = "approved"
        rec.approved_by_user_id = decided_by_user_id
        rec.approved_at = _utcnow()

        if rec.opportunity_id:
            opp = await self.opportunity_service.repository.get_opportunity(
                organization_id, rec.opportunity_id
            )
            if opp:
                opp.status = "approved"

        if request.execute_action:
            if rec.action_type == "workflow_trigger":
                event_name = rec.action_payload.get(
                    "event_name", "converged.recommendation.approved"
                )
                payload = rec.action_payload.get("payload", {})
                runs = await self.workflow_service.handle_event_trigger(
                    organization_id=organization_id,
                    event_name=event_name,
                    payload=payload,
                    sync=True,
                )
                if not runs:
                    rec.action_payload = {
                        **rec.action_payload,
                        "execution": {
                            "status": "no_workflow_matched",
                            "event_name": event_name,
                        },
                    }
                elif runs[0].status == "completed":
                    rec.executed_action_id = str(runs[0].id)
                    rec.status = "executed"
                    rec.action_payload = {
                        **rec.action_payload,
                        "execution": {
                            "status": "workflow_completed",
                            "workflow_run_id": str(runs[0].id),
                        },
                    }
                else:
                    # Dispatched but not completed (waiting approval /
                    # failed): stay approved, record what happened.
                    rec.action_payload = {
                        **rec.action_payload,
                        "execution": {
                            "status": f"workflow_{runs[0].status}",
                            "workflow_run_id": str(runs[0].id),
                        },
                    }
            elif rec.action_type == "content_brief_generation":
                brief_req = ContentBriefCreate(
                    title=rec.title,
                    topic=rec.action_payload.get("topic", rec.title),
                    target_audience=rec.action_payload.get("target_audience", "B2B"),
                    primary_keywords=[rec.action_payload.get("primary_keyword", "SEO")],
                )
                brief = await self.content_service.create_brief(organization_id, brief_req)
                rec.executed_action_id = str(brief.id)
                rec.status = "executed"
                rec.action_payload = {
                    **rec.action_payload,
                    "execution": {"status": "brief_created", "brief_id": str(brief.id)},
                }
            else:
                raise ConvergedIntelligenceError(action_type=rec.action_type)

        if rec.status == "executed":
            parent_run = await self.repository.get_run(organization_id, rec.run_id)
            if parent_run is not None:
                parent_run.actions_dispatched = (parent_run.actions_dispatched or 0) + 1

        await self.session.commit()
        return self._to_rec_response(rec)

    async def list_recommendations(
        self,
        organization_id: UUID,
        status: str | None = None,
        strategic_pillar: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ConvergedRecommendationListResponse:
        items, total = await self.repository.list_recommendations(
            organization_id=organization_id,
            status=status,
            strategic_pillar=strategic_pillar,
            limit=limit,
            offset=offset,
        )
        return ConvergedRecommendationListResponse(
            items=[self._to_rec_response(r) for r in items],
            total=total,
        )

    async def get_recommendation(
        self, organization_id: UUID, recommendation_id: UUID
    ) -> ConvergedRecommendationResponse:
        rec = await self.repository.get_recommendation(organization_id, recommendation_id)
        if not rec:
            raise RecommendationNotFound(recommendation_id)
        return self._to_rec_response(rec)

    async def list_runs(
        self, organization_id: UUID, limit: int = 50, offset: int = 0
    ) -> ConvergedRunsListResponse:
        runs, total = await self.repository.list_runs(organization_id, limit=limit, offset=offset)
        return ConvergedRunsListResponse(
            items=[self._to_run_response(r) for r in runs],
            total=total,
        )

    async def get_run(
        self, organization_id: UUID, run_id: UUID
    ) -> ConvergedIntelligenceRunResponse:
        run = await self.repository.get_run(organization_id, run_id)
        if not run:
            raise RunNotFound(run_id)
        return self._to_run_response(run)

    def _to_rec_response(
        self, model: ConvergedRecommendationModel
    ) -> ConvergedRecommendationResponse:
        return ConvergedRecommendationResponse(
            id=model.id,
            organization_id=model.organization_id,
            run_id=model.run_id,
            opportunity_id=model.opportunity_id,
            title=model.title,
            strategic_pillar=model.strategic_pillar,
            summary=model.summary,
            rationale=model.rationale,
            action_type=model.action_type,
            action_payload=model.action_payload,
            status=model.status,
            impact_score=model.impact_score,
            effort_score=model.effort_score,
            confidence_score=model.confidence_score,
            composite_score=model.composite_score,
            evidence_links=model.evidence_links,
            requires_approval=model.requires_approval,
            approved_by_user_id=model.approved_by_user_id,
            approved_at=model.approved_at,
            executed_action_id=model.executed_action_id,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    def _to_run_response(
        self, model: ConvergedIntelligenceRunModel
    ) -> ConvergedIntelligenceRunResponse:
        return ConvergedIntelligenceRunResponse(
            id=model.id,
            organization_id=model.organization_id,
            initiated_by_user_id=model.initiated_by_user_id,
            status=model.status,
            lookback_days=model.lookback_days,
            total_findings_analyzed=model.total_findings_analyzed,
            recommendations_generated=model.recommendations_generated,
            actions_dispatched=model.actions_dispatched,
            summary=model.summary,
            metrics=model.metrics,
            created_at=model.created_at,
            updated_at=model.updated_at,
            recommendations=[self._to_rec_response(r) for r in (model.recommendations or [])],
        )
