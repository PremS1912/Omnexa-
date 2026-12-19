"""P36 — converged loop over real signals only.

Before this, every candidate opportunity got a recommendation each
run (including evidence-free ones, "derived from 0 evidence
findings", duplicated on every run), the summary claimed analysis
across SEO/Competitors/Trends regardless of inputs, and approving a
workflow-trigger recommendation marked it executed even when the
workflow run had not completed.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization
from omnexa.domains.converged.schemas import (
    ConvergedIntelligenceRunRequest,
    ConvergedRecommendationDecisionRequest,
)
from omnexa.domains.converged.service import ConvergedIntelligenceService
from omnexa.domains.opportunities.models import (
    OpportunityEvidenceModel,
    OpportunityModel,
)


async def _org(session: AsyncSession) -> uuid.UUID:
    org = Organization(name="P36 Org", slug=f"p36-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    return org.id


async def _opportunity(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    kind: str = "seo",
    with_evidence: bool = True,
    source_domain: str = "seo",
) -> OpportunityModel:
    opp = OpportunityModel(
        organization_id=org_id,
        kind=kind,
        title=f"{kind} opportunity {uuid.uuid4().hex[:6]}",
        rationale="Evidence-backed rationale",
        status="candidate",
        dedupe_key=f"{kind}:{uuid.uuid4().hex}",
        affected_entities=["/landing"],
        effort_score=30.0,
        impact_score=85.0,
        urgency_score=90.0,
        commercial_score=80.0,
        competition_score=40.0,
        relevance_score=95.0,
        confidence_score=0.9,
        composite_score=82.5,
    )
    session.add(opp)
    await session.flush()
    if with_evidence:
        session.add(
            OpportunityEvidenceModel(
                organization_id=org_id,
                opportunity_id=opp.id,
                source_domain=source_domain,
                source_id="site_1",
                finding_type="speed_regression",
                metrics={"lcp_sec": 4.2},
            )
        )
        await session.flush()
    return opp


@pytest.mark.asyncio
async def test_evidence_free_opportunities_get_no_recommendation(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _opportunity(session, org_id, with_evidence=True)
    await _opportunity(session, org_id, with_evidence=False)
    await session.commit()

    service = ConvergedIntelligenceService(session)
    run = await service.execute_converged_loop(
        org_id, ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    )
    assert len(run.recommendations) == 1
    assert run.total_findings_analyzed == 1
    assert run.metrics["candidates_considered"] == 2
    assert run.metrics["skipped_no_evidence"] == 1
    assert run.metrics["evidence_by_source_domain"] == {"seo": 1}
    assert "sources: seo" in run.summary
    assert run.recommendations[0].evidence_links  # never empty


@pytest.mark.asyncio
async def test_second_run_does_not_duplicate_recommendations(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _opportunity(session, org_id, with_evidence=True)
    await session.commit()

    service = ConvergedIntelligenceService(session)
    request = ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    first = await service.execute_converged_loop(org_id, request)
    second = await service.execute_converged_loop(org_id, request)
    assert len(first.recommendations) == 1
    assert len(second.recommendations) == 0
    assert second.metrics["skipped_duplicate"] == 1
    listing = await service.list_recommendations(org_id)
    assert listing.total == 1


@pytest.mark.asyncio
async def test_no_signals_no_recommendations_honest_summary(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await session.commit()
    service = ConvergedIntelligenceService(session)
    run = await service.execute_converged_loop(
        org_id, ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    )
    assert run.recommendations == []
    assert run.total_findings_analyzed == 0
    assert "sources: none" in run.summary


@pytest.mark.asyncio
async def test_approve_without_matching_workflow_not_executed(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _opportunity(session, org_id, kind="seo", with_evidence=True)
    await session.commit()

    service = ConvergedIntelligenceService(session)
    run = await service.execute_converged_loop(
        org_id, ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    )
    rec = run.recommendations[0]
    assert rec.action_type == "workflow_trigger"
    decided = await service.decide_recommendation(
        org_id,
        rec.id,
        ConvergedRecommendationDecisionRequest(decision="approve", execute_action=True),
    )
    # No workflow listens for seo.critical_issue.detected in this org:
    # approved, honestly not executed.
    assert decided.status == "approved"
    assert decided.executed_action_id is None
    assert decided.action_payload["execution"]["status"] == "no_workflow_matched"


@pytest.mark.asyncio
async def test_approve_content_brief_executes_and_counts_dispatch(
    session: AsyncSession,
) -> None:
    org_id = await _org(session)
    await _opportunity(session, org_id, kind="content", with_evidence=True, source_domain="content")
    await session.commit()

    service = ConvergedIntelligenceService(session)
    run = await service.execute_converged_loop(
        org_id, ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    )
    rec = run.recommendations[0]
    assert rec.action_type == "content_brief_generation"
    decided = await service.decide_recommendation(
        org_id,
        rec.id,
        ConvergedRecommendationDecisionRequest(decision="approve", execute_action=True),
    )
    assert decided.status == "executed"
    assert decided.executed_action_id
    refreshed = await service.get_run(org_id, run.id)
    assert refreshed.actions_dispatched == 1
