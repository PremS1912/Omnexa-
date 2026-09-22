"""Comprehensive test suite for Phase 22 Daily Opportunity Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.competitor.models import CompetitorKeywordRankingModel, CompetitorModel
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.opportunities.schemas import (
    EvidenceItemCreate,
    OpportunityCreate,
    OpportunityDecisionCreate,
    OpportunityGenerateRequest,
    OpportunityOutcomeCreate,
)
from omnexa.domains.opportunities.scoring import (
    calculate_composite_score,
    evaluate_soundness_flags,
)
from omnexa.domains.opportunities.service import OpportunityService
from omnexa.domains.seo.models import SEOMetricObservationModel, SEOSiteConnectionModel
from omnexa.domains.trends.models import TrendClusterModel, TrendScoreModel
from omnexa.jobs.worker import JobWorker


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _create_test_org(session: AsyncSession) -> Organization:
    org_id = uuid4()
    org = Organization(id=org_id, name="Opportunity Test Org", slug=f"opp-org-{org_id.hex[:8]}")
    session.add(org)
    await session.commit()
    return org


async def _create_auth_headers(
    session: AsyncSession, async_client: AsyncClient, org: Organization
) -> dict[str, str]:
    email = f"user-{uuid4().hex[:8]}@example.com"
    reg_resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Opp Tester"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    token = reg_resp.json()["tokens"]["access_token"]

    res = await session.execute(select(User).where(User.email == email))
    user_obj = res.scalar_one()

    membership = OrganizationMembership(
        user_id=user_obj.id,
        organization_id=org.id,
        role="admin",
    )
    session.add(membership)
    await session.commit()

    return {
        "Authorization": f"Bearer {token}",
        "X-Organization-ID": str(org.id),
    }


# =============================================================================
# 1. Deterministic Scoring & Soundness Rules
# =============================================================================


def test_deterministic_scoring_fixtures():
    """Verify scoring produces identical, reproducible results for fixed inputs."""
    comp1, breakdown1 = calculate_composite_score(
        effort=20.0,
        impact=80.0,
        urgency=75.0,
        commercial=70.0,
        competition=30.0,
        relevance=85.0,
        confidence=0.90,
    )
    comp2, breakdown2 = calculate_composite_score(
        effort=20.0,
        impact=80.0,
        urgency=75.0,
        commercial=70.0,
        competition=30.0,
        relevance=85.0,
        confidence=0.90,
    )
    assert comp1 == comp2
    assert breakdown1 == breakdown2
    assert comp1 > 0.0
    assert "formula" in breakdown1
    assert breakdown1["confidence"] == 0.90


def test_confidence_scaling_and_effort_friction():
    """Verify confidence scaling and effort penalty behavior."""
    comp_high, _ = calculate_composite_score(
        effort=30.0,
        impact=70.0,
        urgency=60.0,
        commercial=60.0,
        competition=40.0,
        relevance=80.0,
        confidence=1.0,
    )
    comp_low, _ = calculate_composite_score(
        effort=30.0,
        impact=70.0,
        urgency=60.0,
        commercial=60.0,
        competition=40.0,
        relevance=80.0,
        confidence=0.5,
    )
    assert comp_high > comp_low
    assert abs((comp_high * 0.5) - comp_low) <= 0.05

    comp_low_effort, _ = calculate_composite_score(
        effort=10.0,
        impact=80.0,
        urgency=60.0,
        commercial=60.0,
        competition=20.0,
        relevance=80.0,
        confidence=0.8,
    )
    comp_high_effort, _ = calculate_composite_score(
        effort=90.0,
        impact=80.0,
        urgency=60.0,
        commercial=60.0,
        competition=20.0,
        relevance=80.0,
        confidence=0.8,
    )
    assert comp_low_effort > comp_high_effort


def test_soundness_flags_evaluation():
    """Verify soundness flags detect risks without optimistic assumptions."""
    flags_thin = evaluate_soundness_flags(
        evidence_count=1, effort=20.0, impact=60.0, urgency=50.0, confidence=0.8
    )
    assert "thin_evidence" in flags_thin

    flags_bad_leverage = evaluate_soundness_flags(
        evidence_count=3, effort=85.0, impact=30.0, urgency=40.0, confidence=0.8
    )
    assert "high_effort_low_impact" in flags_bad_leverage

    flags_uncalibrated = evaluate_soundness_flags(
        evidence_count=2, effort=30.0, impact=60.0, urgency=50.0, confidence=0.3
    )
    assert "uncalibrated_confidence" in flags_uncalibrated

    flags_urgency = evaluate_soundness_flags(
        evidence_count=2, effort=30.0, impact=60.0, urgency=90.0, confidence=0.8
    )
    assert "high_urgency_decay_risk" in flags_urgency


# =============================================================================
# 2. Cross-Domain Finding Harvesting & Deduplication
# =============================================================================


@pytest.mark.asyncio
async def test_cross_domain_opportunity_generation(session: AsyncSession):
    """Test generating opportunities from SEO, competitor, market, and trend signals."""
    org = await _create_test_org(session)
    service = OpportunityService(session)

    # 1. Setup SEO Finding (Site connection + landing page observation)
    site = SEOSiteConnectionModel(
        id=uuid4(),
        organization_id=org.id,
        site_url="https://example.com",
        display_name="Example Site",
    )
    session.add(site)
    t_bucket = (_utcnow() - timedelta(days=2)).strftime("%Y-%m-%d")
    obs1 = SEOMetricObservationModel(
        organization_id=org.id,
        site_id=site.id,
        entity_type="landing_page",
        entity_id="https://example.com/pricing",
        metric="impressions",
        value=15000.0,
        time_bucket=t_bucket,
        source="google_search_console",
    )
    obs2 = SEOMetricObservationModel(
        organization_id=org.id,
        site_id=site.id,
        entity_type="landing_page",
        entity_id="https://example.com/pricing",
        metric="clicks",
        value=120.0,
        time_bucket=t_bucket,
        source="google_search_console",
    )
    obs3 = SEOMetricObservationModel(
        organization_id=org.id,
        site_id=site.id,
        entity_type="landing_page",
        entity_id="https://example.com/pricing",
        metric="sessions",
        value=450.0,
        time_bucket=t_bucket,
        source="google_analytics",
    )
    session.add_all([obs1, obs2, obs3])

    # 2. Setup Competitor Finding (Competitor keyword ranking gap)
    comp = CompetitorModel(
        id=uuid4(),
        organization_id=org.id,
        domain="rival.com",
        name="Rival Corp",
    )
    session.add(comp)
    ranking = CompetitorKeywordRankingModel(
        organization_id=org.id,
        competitor_id=comp.id,
        keyword="enterprise ai workflow",
        position=2,
        search_volume=8000,
        difficulty=55,
        time_bucket="2026-W37",
        url="https://rival.com/ai-workflow",
    )
    session.add(ranking)

    # 3. Setup Trend Finding (Surging trend cluster & score)
    cluster = TrendClusterModel(
        id=uuid4(),
        organization_id=org.id,
        cluster_key="cluster-agent-analytics",
        name="Agentic Analytics",
        primary_topic="Agent Analytics",
        aliases=["agent analytics", "agentic analytics"],
        status="active",
        signal_count=12,
        latest_momentum_score=85.0,
        latest_composite_score=78.0,
    )
    session.add(cluster)
    score = TrendScoreModel(
        organization_id=org.id,
        cluster_id=cluster.id,
        time_bucket=f"{_utcnow().year}-W{_utcnow().isocalendar()[1]:02d}",
        region="US",
        language="en",
        momentum_score=85.0,
        market_relevance_score=80.0,
        commercial_intent_score=75.0,
        competition_score=40.0,
        search_opportunity_score=70.0,
        composite_score=78.0,
        confidence=0.85,
        sample_size=12,
        contributing_sources=["news", "reddit"],
        dimension_weights={},
    )
    session.add(score)
    await session.commit()

    # Trigger Opportunity Generation
    gen_req = OpportunityGenerateRequest(lookback_days=30, scoring_version="v1.0.0")
    res = await service.generate_opportunities(org.id, gen_req)

    assert res.total_generated >= 3
    assert res.created_count >= 3
    assert res.discarded_no_evidence_count == 0

    opps, total = await service.repository.list_opportunities(org.id)
    assert total >= 3
    kinds = {o.kind for o in opps}
    assert "content" in kinds or "seo" in kinds or "trend" in kinds

    for opp in opps:
        assert len(opp.evidences) >= 1
        assert opp.composite_score > 0.0
        assert opp.status == "candidate"


@pytest.mark.asyncio
async def test_opportunity_deduplication_and_evidence_merging(session: AsyncSession):
    """Verify that running generation again merges new evidence into existing candidate without duplication."""
    org = await _create_test_org(session)
    service = OpportunityService(session)

    comp = CompetitorModel(
        id=uuid4(), organization_id=org.id, domain="competitor-a.com", name="Competitor A"
    )
    session.add(comp)
    ranking1 = CompetitorKeywordRankingModel(
        organization_id=org.id,
        competitor_id=comp.id,
        keyword="saas metrics dashboard",
        position=3,
        search_volume=5000,
        difficulty=45,
        time_bucket="2026-W37",
    )
    session.add(ranking1)
    await session.commit()

    res1 = await service.generate_opportunities(
        org.id, OpportunityGenerateRequest(lookback_days=30)
    )
    assert res1.created_count >= 1

    comp2 = CompetitorModel(
        id=uuid4(), organization_id=org.id, domain="competitor-b.com", name="Competitor B"
    )
    session.add(comp2)
    ranking2 = CompetitorKeywordRankingModel(
        organization_id=org.id,
        competitor_id=comp2.id,
        keyword="saas metrics dashboard",
        position=1,
        search_volume=5000,
        difficulty=45,
        time_bucket="2026-W37",
    )
    session.add(ranking2)
    await session.commit()

    res2 = await service.generate_opportunities(
        org.id, OpportunityGenerateRequest(lookback_days=30)
    )
    assert res2.created_count == 0
    assert res2.updated_count >= 1

    opps, total = await service.repository.list_opportunities(org.id)
    target_opp = next(o for o in opps if "saas metrics dashboard" in o.dedupe_key)
    assert target_opp is not None
    assert len(target_opp.evidences) >= 1


# =============================================================================
# 3. Daily Brief Compilation & Decisions Lifecycle
# =============================================================================


@pytest.mark.asyncio
async def test_daily_brief_compilation_and_capping(session: AsyncSession):
    """Test compiling the bounded daily brief and verifying suppression."""
    org = await _create_test_org(session)
    service = OpportunityService(session)

    for i in range(7):
        await service.create_opportunity(
            org.id,
            OpportunityCreate(
                kind="content",
                title=f"Opportunity action item {i}",
                rationale=f"Rationale for opportunity item {i}",
                dedupe_key=f"test:opp:{i}",
                effort_score=20.0 + (i * 5),
                impact_score=50.0 + (i * 7),
                urgency_score=60.0 + (i * 4),
                commercial_score=50.0 + (i * 6),
                confidence_score=0.85,
                evidence=[
                    EvidenceItemCreate(
                        source_domain="manual",
                        finding_type="test_finding",
                        metrics={"index": i},
                    )
                ],
            ),
        )

    today_str = _utcnow().strftime("%Y-%m-%d")
    brief = await service.get_or_compile_daily_brief(org.id, brief_date=today_str, limit=3)

    assert brief.brief_date == today_str
    assert brief.total_candidates_evaluated == 7
    assert len(brief.items) == 3
    assert brief.suppressed_count == 4
    assert brief.items[0].rank == 1
    assert brief.items[0].opportunity.composite_score >= brief.items[1].opportunity.composite_score

    cached_brief = await service.get_or_compile_daily_brief(
        org.id, brief_date=today_str, limit=3, force_refresh=False
    )
    assert cached_brief.id == brief.id
    assert len(cached_brief.items) == 3


@pytest.mark.asyncio
async def test_decision_lifecycle_and_outcome_recording(session: AsyncSession):
    """Test approve/dismiss/defer decision states and outcome tracking."""
    org = await _create_test_org(session)
    service = OpportunityService(session)

    opp = await service.create_opportunity(
        org.id,
        OpportunityCreate(
            kind="seo",
            title="Fix metadata on top landing page",
            rationale="Low CTR with 20k impressions.",
            dedupe_key="test:decisions:opp-1",
            evidence=[
                EvidenceItemCreate(
                    source_domain="seo",
                    finding_type="low_ctr",
                    metrics={"impressions": 20000},
                )
            ],
        ),
    )
    assert opp.status == "candidate"

    # Defer decision
    dec_defer = await service.record_decision(
        org.id,
        opp.id,
        OpportunityDecisionCreate(decision="defer", reason="Postponing to next sprint"),
    )
    assert dec_defer.decision == "defer"
    opp_after_defer = await service.get_opportunity(org.id, opp.id)
    assert opp_after_defer is not None
    assert opp_after_defer.status == "deferred"

    # Approve decision
    dec_approve = await service.record_decision(
        org.id,
        opp.id,
        OpportunityDecisionCreate(decision="approve", reason="Approved for automation execution"),
    )
    assert dec_approve.decision == "approve"
    opp_after_approve = await service.get_opportunity(org.id, opp.id)
    assert opp_after_approve is not None
    assert opp_after_approve.status == "approved"

    # Record outcome after execution
    outcome = await service.record_outcome(
        org.id,
        opp.id,
        OpportunityOutcomeCreate(
            target_metric="organic_clicks_delta",
            baseline_value=120.0,
            measured_value=480.0,
            measurement_window_days=14,
            notes="Metadata rewrite yielded 4x click growth over 14 days.",
        ),
    )
    assert outcome.delta_value == 360.0
    opp_after_outcome = await service.get_opportunity(org.id, opp.id)
    assert opp_after_outcome is not None
    assert opp_after_outcome.status == "actioned"
    assert len(opp_after_outcome.outcomes) == 1
    assert len(opp_after_outcome.decisions) == 2


@pytest.mark.asyncio
async def test_opportunity_decay_and_staleness_expiration(session: AsyncSession):
    """Test exponential decay and automatic retirement of stale opportunities."""
    org = await _create_test_org(session)
    service = OpportunityService(session)

    old_time = _utcnow() - timedelta(days=40)
    opp = await service.create_opportunity(
        org.id,
        OpportunityCreate(
            kind="trend",
            title="Old trend surge",
            rationale="Old breakout trend.",
            dedupe_key="test:decay:old-trend",
            urgency_score=80.0,
            impact_score=70.0,
            evidence=[
                EvidenceItemCreate(
                    source_domain="trends",
                    finding_type="trend_surge",
                    metrics={"momentum": 80.0},
                    observed_at=old_time,
                )
            ],
        ),
    )

    decay_res = await service.decay_and_expire(
        org.id, decay_factor=0.90, staleness_threshold_days=30
    )
    assert decay_res.expired_count >= 1

    opp_updated = await service.get_opportunity(org.id, opp.id)
    assert opp_updated is not None
    assert opp_updated.status == "expired"


# =============================================================================
# 4. Multi-Tenant Isolation & Worker Jobs
# =============================================================================


@pytest.mark.asyncio
async def test_opportunity_tenant_isolation(session: AsyncSession):
    """Verify opportunities and daily briefs in Org A are completely invisible to Org B."""
    org_a = await _create_test_org(session)
    org_b = await _create_test_org(session)

    service = OpportunityService(session)

    opp_a = await service.create_opportunity(
        org_a.id,
        OpportunityCreate(
            kind="seo",
            title="Org A Private Opportunity",
            rationale="Private finding for Org A only.",
            dedupe_key="org-a:opp:1",
            evidence=[
                EvidenceItemCreate(source_domain="seo", finding_type="issue", metrics={"id": 1})
            ],
        ),
    )

    opps_b, total_b = await service.repository.list_opportunities(org_b.id)
    assert total_b == 0
    assert len(opps_b) == 0

    opp_b_fetch = await service.get_opportunity(org_b.id, opp_a.id)
    assert opp_b_fetch is None

    with pytest.raises(ValueError, match="not found"):
        await service.record_decision(
            org_b.id, opp_a.id, OpportunityDecisionCreate(decision="approve")
        )


@pytest.mark.asyncio
async def test_opportunity_worker_jobs(session: AsyncSession):
    """Test background worker processing opportunity job types."""
    org = await _create_test_org(session)
    worker = JobWorker(worker_id="test-opp-worker")

    job1 = JobModel(
        organization_id=org.id,
        type="opportunity.generate_and_score",
        payload={"lookback_days": 30, "scoring_version": "v1.0.0"},
    )
    res1 = await worker._execute(session, job1, None)
    assert "total_generated" in res1
    assert "scoring_version" in res1

    job2 = JobModel(
        organization_id=org.id,
        type="opportunity.compile_daily_brief",
        payload={"limit": 5, "force_refresh": True},
    )
    res2 = await worker._execute(session, job2, None)
    assert "brief_id" in res2
    assert "brief_date" in res2

    job3 = JobModel(
        organization_id=org.id,
        type="opportunity.decay_and_expire",
        payload={"decay_factor": 0.95, "staleness_threshold_days": 30},
    )
    res3 = await worker._execute(session, job3, None)
    assert "evaluated_count" in res3


# =============================================================================
# 5. HTTP API Endpoint Tests
# =============================================================================


@pytest.mark.asyncio
async def test_opportunities_api_lifecycle(session: AsyncSession, async_client: AsyncClient):
    """Test complete HTTP API lifecycle for /api/v1/opportunities."""
    org = await _create_test_org(session)
    headers = await _create_auth_headers(session, async_client, org)

    # 1. POST /api/v1/opportunities
    create_payload = {
        "kind": "content",
        "title": "API Created Opportunity",
        "rationale": "Detailed rationale for API test candidate.",
        "dedupe_key": "api:opp:test-1",
        "effort_score": 30.0,
        "impact_score": 75.0,
        "urgency_score": 80.0,
        "commercial_score": 70.0,
        "confidence_score": 0.85,
        "evidence": [
            {
                "source_domain": "seo",
                "finding_type": "test_finding",
                "metrics": {"ctr": 0.02},
            }
        ],
    }
    resp = await async_client.post("/api/v1/opportunities", json=create_payload, headers=headers)
    assert resp.status_code == 201, resp.text
    opp_data = resp.json()
    opp_id = opp_data["id"]
    assert opp_data["title"] == "API Created Opportunity"
    assert opp_data["composite_score"] > 0.0

    # 2. GET /api/v1/opportunities/{id}
    resp = await async_client.get(f"/api/v1/opportunities/{opp_id}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == opp_id

    # 3. GET /api/v1/opportunities
    resp = await async_client.get("/api/v1/opportunities", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1

    # 4. PATCH /api/v1/opportunities/{id}
    resp = await async_client.patch(
        f"/api/v1/opportunities/{opp_id}",
        json={"title": "Updated Title via API"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Updated Title via API"

    # 5. POST /api/v1/opportunities/{id}/decisions
    resp = await async_client.post(
        f"/api/v1/opportunities/{opp_id}/decisions",
        json={"decision": "approve", "reason": "Approved by lead editor"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["decision"] == "approve"

    # 6. POST /api/v1/opportunities/{id}/outcomes
    resp = await async_client.post(
        f"/api/v1/opportunities/{opp_id}/outcomes",
        json={
            "target_metric": "organic_sessions",
            "baseline_value": 1000.0,
            "measured_value": 1500.0,
            "measurement_window_days": 30,
            "notes": "50% organic traffic lift recorded.",
        },
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["delta_value"] == 500.0

    # 7. GET /api/v1/opportunities/daily-brief
    resp = await async_client.get("/api/v1/opportunities/daily-brief?limit=5", headers=headers)
    assert resp.status_code == 200
    brief_data = resp.json()
    assert "items" in brief_data
    assert "total_candidates_evaluated" in brief_data

    # 8. POST /api/v1/opportunities/decay
    resp = await async_client.post(
        "/api/v1/opportunities/decay",
        json={"decay_factor": 0.95, "staleness_threshold_days": 30},
        headers=headers,
    )
    assert resp.status_code == 200
    assert "evaluated_count" in resp.json()

    # 9. Validation error: creating opportunity without evidence
    bad_payload = {
        "kind": "content",
        "title": "No evidence opp",
        "rationale": "Should be rejected",
        "evidence": [],
    }
    resp = await async_client.post("/api/v1/opportunities", json=bad_payload, headers=headers)
    assert resp.status_code == 400
