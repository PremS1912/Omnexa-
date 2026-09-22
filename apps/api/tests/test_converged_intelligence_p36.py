"""Unit and integration tests for Phase 36: Converged Final Intelligence Layer."""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.auth.service import create_access_token, hash_password
from omnexa.domains.converged.schemas import (
    ConvergedIntelligenceRunRequest,
    ConvergedRecommendationDecisionRequest,
)
from omnexa.domains.converged.service import ConvergedIntelligenceService
from omnexa.domains.opportunities.models import OpportunityEvidenceModel, OpportunityModel


async def _create_test_user_and_org(
    session: AsyncSession,
    role: str = "owner",
    email_prefix: str = "strategist",
) -> tuple[User, Organization, str]:
    user = User(
        email=f"{email_prefix}_{uuid4().hex[:8]}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        first_name="Lead",
        last_name="Strategist",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Converged Org {uuid4().hex[:6]}",
        slug=f"converged-org-{uuid4().hex[:6]}",
    )
    session.add(org)
    await session.flush()

    membership = OrganizationMembership(
        user_id=user.id,
        organization_id=org.id,
        role=role,
    )
    session.add(membership)
    await session.flush()

    token = create_access_token(user.id, org.id, uuid4())
    return user, org, token


@pytest.mark.asyncio
async def test_converged_intelligence_loop_service(session: AsyncSession) -> None:
    user, org, _ = await _create_test_user_and_org(session, role="owner")

    opp = OpportunityModel(
        organization_id=org.id,
        kind="seo",
        title="Protect organic traffic on high-intent landing page",
        rationale="Page speed and indexing degradation detected on checkout.",
        status="candidate",
        dedupe_key="seo:perf:landing_checkout",
        affected_entities=["/checkout"],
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

    ev = OpportunityEvidenceModel(
        organization_id=org.id,
        opportunity_id=opp.id,
        source_domain="seo",
        source_id="site_1",
        finding_type="speed_regression",
        metrics={"lcp_sec": 4.2},
    )
    session.add(ev)
    await session.commit()

    service = ConvergedIntelligenceService(session)
    run_req = ConvergedIntelligenceRunRequest(lookback_days=14, min_confidence=0.5)
    run_res = await service.execute_converged_loop(org.id, run_req, initiated_by_user_id=user.id)

    assert run_res.organization_id == org.id
    assert run_res.status == "completed"
    assert len(run_res.recommendations) >= 1

    rec = run_res.recommendations[0]
    assert rec.strategic_pillar == "Search Engine Optimization"
    assert rec.status == "pending_approval"
    assert rec.requires_approval is True

    # Test recommendation listing
    rec_list = await service.list_recommendations(org.id)
    assert rec_list.total >= 1

    # Test recommendation approval
    dec_req = ConvergedRecommendationDecisionRequest(decision="approve", execute_action=True)
    dec_res = await service.decide_recommendation(
        org.id, rec.id, dec_req, decided_by_user_id=user.id
    )
    assert dec_res.status in ("approved", "executed")
    assert dec_res.approved_by_user_id == user.id


@pytest.mark.asyncio
async def test_converged_intelligence_api_endpoints(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    user, org, token = await _create_test_user_and_org(session, role="owner")
    headers = {"Authorization": f"Bearer {token}"}

    # Trigger run via API
    run_payload = {
        "lookback_days": 30,
        "auto_generate_opportunities": True,
        "min_confidence": 0.3,
    }
    res = await async_client.post(
        f"/api/v1/intelligence/converged/runs?organization_id={org.id}",
        json=run_payload,
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    run_id = data["id"]

    # List runs
    res_list = await async_client.get(
        f"/api/v1/intelligence/converged/runs?organization_id={org.id}",
        headers=headers,
    )
    assert res_list.status_code == 200
    assert len(res_list.json()["items"]) >= 1

    # Get run detail
    res_detail = await async_client.get(
        f"/api/v1/intelligence/converged/runs/{run_id}?organization_id={org.id}",
        headers=headers,
    )
    assert res_detail.status_code == 200
    assert res_detail.json()["id"] == run_id

    # List recommendations
    res_recs = await async_client.get(
        f"/api/v1/intelligence/converged/recommendations?organization_id={org.id}",
        headers=headers,
    )
    assert res_recs.status_code == 200

    # Test recommendation detail & decision via API
    rec_items = res_recs.json()["items"]
    if rec_items:
        rec_id = rec_items[0]["id"]
        res_rec_detail = await async_client.get(
            f"/api/v1/intelligence/converged/recommendations/{rec_id}?organization_id={org.id}",
            headers=headers,
        )
        assert res_rec_detail.status_code == 200
        assert res_rec_detail.json()["id"] == rec_id

        # Decide recommendation (Approve)
        dec_payload = {"decision": "approve", "execute_action": True}
        res_decide = await async_client.post(
            f"/api/v1/intelligence/converged/recommendations/{rec_id}/decide?organization_id={org.id}",
            json=dec_payload,
            headers=headers,
        )
        assert res_decide.status_code == 200
        assert res_decide.json()["status"] in ("approved", "executed")


@pytest.mark.asyncio
async def test_converged_intelligence_tenant_isolation_e2e(
    session: AsyncSession, async_client: AsyncClient
) -> None:
    """Validate cross-tenant isolation and complete intelligence loop."""
    user_a, org_a, token_a = await _create_test_user_and_org(
        session, role="owner", email_prefix="tenant_a"
    )
    user_b, org_b, token_b = await _create_test_user_and_org(
        session, role="owner", email_prefix="tenant_b"
    )

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Org A triggers run
    res_a = await async_client.post(
        f"/api/v1/intelligence/converged/runs?organization_id={org_a.id}",
        json={"lookback_days": 14, "auto_generate_opportunities": True},
        headers=headers_a,
    )
    assert res_a.status_code == 200
    run_a_id = res_a.json()["id"]

    # Org B attempts to access Org A's run -> 404
    res_b_attempt = await async_client.get(
        f"/api/v1/intelligence/converged/runs/{run_a_id}?organization_id={org_b.id}",
        headers=headers_b,
    )
    assert res_b_attempt.status_code == 404

    # Org B lists runs -> sees 0 runs
    res_b_runs = await async_client.get(
        f"/api/v1/intelligence/converged/runs?organization_id={org_b.id}",
        headers=headers_b,
    )
    assert res_b_runs.status_code == 200
    assert len(res_b_runs.json()["items"]) == 0
