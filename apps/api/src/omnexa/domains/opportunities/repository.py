"""Daily Opportunity Engine repository."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.domains.opportunities.models import (
    DailyBriefModel,
    OpportunityDecisionModel,
    OpportunityEvidenceModel,
    OpportunityModel,
    OpportunityOutcomeModel,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class OpportunityRepository:
    """Repository handling database operations for opportunities, evidence, decisions, briefs, and outcomes."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # =========================================================================
    # Opportunities CRUD
    # =========================================================================

    async def get_opportunity(
        self, organization_id: UUID, opportunity_id: UUID
    ) -> OpportunityModel | None:
        stmt = (
            select(OpportunityModel)
            .where(
                OpportunityModel.organization_id == organization_id,
                OpportunityModel.id == opportunity_id,
            )
            .options(
                selectinload(OpportunityModel.evidences),
                selectinload(OpportunityModel.decisions),
                selectinload(OpportunityModel.outcomes),
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_opportunity_by_dedupe(
        self, organization_id: UUID, dedupe_key: str
    ) -> OpportunityModel | None:
        stmt = (
            select(OpportunityModel)
            .where(
                OpportunityModel.organization_id == organization_id,
                OpportunityModel.dedupe_key == dedupe_key,
            )
            .options(
                selectinload(OpportunityModel.evidences),
                selectinload(OpportunityModel.decisions),
                selectinload(OpportunityModel.outcomes),
            )
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def create_opportunity(
        self,
        organization_id: UUID,
        kind: str,
        title: str,
        rationale: str,
        dedupe_key: str,
        affected_entities: list[Any] | None = None,
        effort_score: float = 50.0,
        impact_score: float = 50.0,
        urgency_score: float = 50.0,
        commercial_score: float = 50.0,
        competition_score: float = 50.0,
        relevance_score: float = 50.0,
        confidence_score: float = 0.5,
        composite_score: float = 0.0,
        score_breakdown: dict[str, Any] | None = None,
        soundness_flags: list[str] | None = None,
        scoring_version: str = "v1.0.0",
        expires_at: datetime | None = None,
        status: str = "candidate",
    ) -> OpportunityModel:
        opp = OpportunityModel(
            organization_id=organization_id,
            kind=kind,
            title=title,
            rationale=rationale,
            dedupe_key=dedupe_key,
            status=status,
            affected_entities=affected_entities or [],
            effort_score=effort_score,
            impact_score=impact_score,
            urgency_score=urgency_score,
            commercial_score=commercial_score,
            competition_score=competition_score,
            relevance_score=relevance_score,
            confidence_score=confidence_score,
            composite_score=composite_score,
            score_breakdown=score_breakdown or {},
            soundness_flags=soundness_flags or [],
            scoring_version=scoring_version,
            expires_at=expires_at,
        )
        self.session.add(opp)
        await self.session.flush()
        return opp

    async def delete_opportunity(self, organization_id: UUID, opportunity_id: UUID) -> bool:
        stmt = delete(OpportunityModel).where(
            OpportunityModel.organization_id == organization_id,
            OpportunityModel.id == opportunity_id,
        )
        res = await self.session.execute(stmt)
        count = getattr(res, "rowcount", 0)
        return bool(count and count > 0)

    async def list_opportunities(
        self,
        organization_id: UUID,
        status: str | None = None,
        kind: str | None = None,
        min_score: float | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[OpportunityModel], int]:
        stmt = select(OpportunityModel).where(OpportunityModel.organization_id == organization_id)
        count_stmt = select(func.count(OpportunityModel.id)).where(
            OpportunityModel.organization_id == organization_id
        )

        if status is not None:
            stmt = stmt.where(OpportunityModel.status == status)
            count_stmt = count_stmt.where(OpportunityModel.status == status)
        if kind is not None:
            stmt = stmt.where(OpportunityModel.kind == kind)
            count_stmt = count_stmt.where(OpportunityModel.kind == kind)
        if min_score is not None:
            stmt = stmt.where(OpportunityModel.composite_score >= min_score)
            count_stmt = count_stmt.where(OpportunityModel.composite_score >= min_score)

        count_res = await self.session.execute(count_stmt)
        total = count_res.scalar_one() or 0

        offset = max(0, (page - 1) * limit)
        stmt = (
            stmt.options(
                selectinload(OpportunityModel.evidences),
                selectinload(OpportunityModel.decisions),
                selectinload(OpportunityModel.outcomes),
            )
            .order_by(OpportunityModel.composite_score.desc(), OpportunityModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    # =========================================================================
    # Evidence, Decisions & Outcomes
    # =========================================================================

    async def add_evidence(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        source_domain: str,
        finding_type: str,
        source_id: str | None = None,
        time_bucket: str | None = None,
        metrics: dict[str, Any] | None = None,
        observed_at: datetime | None = None,
    ) -> OpportunityEvidenceModel:
        evidence = OpportunityEvidenceModel(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            source_domain=source_domain,
            source_id=source_id,
            finding_type=finding_type,
            time_bucket=time_bucket,
            metrics=metrics or {},
            observed_at=observed_at or _utcnow(),
        )
        self.session.add(evidence)
        await self.session.flush()
        return evidence

    async def create_decision(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        decision: str,
        decided_by: UUID | None = None,
        reason: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> OpportunityDecisionModel:
        record = OpportunityDecisionModel(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            decision=decision,
            decided_by=decided_by,
            reason=reason,
            metadata_json=metadata_json or {},
            decided_at=_utcnow(),
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def create_outcome(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        target_metric: str,
        baseline_value: float,
        measured_value: float,
        measurement_window_days: int = 30,
        notes: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> OpportunityOutcomeModel:
        delta = measured_value - baseline_value
        outcome = OpportunityOutcomeModel(
            organization_id=organization_id,
            opportunity_id=opportunity_id,
            target_metric=target_metric,
            baseline_value=baseline_value,
            measured_value=measured_value,
            delta_value=delta,
            measurement_window_days=measurement_window_days,
            notes=notes,
            metadata_json=metadata_json or {},
            measured_at=_utcnow(),
        )
        self.session.add(outcome)
        await self.session.flush()
        return outcome

    # =========================================================================
    # Daily Briefs & Candidate Queries
    # =========================================================================

    async def get_daily_brief(
        self, organization_id: UUID, brief_date: str
    ) -> DailyBriefModel | None:
        stmt = select(DailyBriefModel).where(
            DailyBriefModel.organization_id == organization_id,
            DailyBriefModel.brief_date == brief_date,
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def save_daily_brief(
        self,
        organization_id: UUID,
        brief_date: str,
        scoring_version: str,
        total_candidates_evaluated: int,
        suppressed_count: int,
        top_items: list[dict[str, Any]],
        summary: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> DailyBriefModel:
        existing = await self.get_daily_brief(organization_id, brief_date)
        if existing is not None:
            existing.scoring_version = scoring_version
            existing.total_candidates_evaluated = total_candidates_evaluated
            existing.suppressed_count = suppressed_count
            existing.top_items = top_items
            existing.summary = summary
            existing.metadata_json = metadata_json or {}
            await self.session.flush()
            return existing

        brief = DailyBriefModel(
            organization_id=organization_id,
            brief_date=brief_date,
            scoring_version=scoring_version,
            total_candidates_evaluated=total_candidates_evaluated,
            suppressed_count=suppressed_count,
            top_items=top_items,
            summary=summary,
            metadata_json=metadata_json or {},
        )
        self.session.add(brief)
        await self.session.flush()
        return brief

    async def list_daily_briefs(
        self, organization_id: UUID, page: int = 1, limit: int = 20
    ) -> tuple[list[DailyBriefModel], int]:
        stmt = select(DailyBriefModel).where(DailyBriefModel.organization_id == organization_id)
        count_stmt = select(func.count(DailyBriefModel.id)).where(
            DailyBriefModel.organization_id == organization_id
        )

        count_res = await self.session.execute(count_stmt)
        total = count_res.scalar_one() or 0

        offset = max(0, (page - 1) * limit)
        stmt = stmt.order_by(DailyBriefModel.brief_date.desc()).offset(offset).limit(limit)
        res = await self.session.execute(stmt)
        return list(res.scalars().all()), total

    async def get_active_candidates(self, organization_id: UUID) -> list[OpportunityModel]:
        stmt = (
            select(OpportunityModel)
            .where(
                OpportunityModel.organization_id == organization_id,
                OpportunityModel.status.in_(["candidate", "briefed"]),
            )
            .options(
                selectinload(OpportunityModel.evidences),
                selectinload(OpportunityModel.decisions),
                selectinload(OpportunityModel.outcomes),
            )
            .order_by(OpportunityModel.composite_score.desc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())
