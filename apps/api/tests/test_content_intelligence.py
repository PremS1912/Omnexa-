"""Comprehensive test suite for Phase 23 Content Intelligence."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, OrganizationMembership, User
from omnexa.domains.content.grounding import evaluate_text_grounding, extract_claims
from omnexa.domains.content.optimizer import (
    calculate_readability,
    evaluate_keywords,
    optimize_content,
)
from omnexa.domains.content.schemas import (
    ContentApprovalCreate,
    ContentBriefCreate,
    ContentBriefUpdate,
    ContentCitationCreate,
    ContentDraftCreate,
    GenerateDraftRequest,
)
from omnexa.domains.content.service import ContentService
from omnexa.domains.jobs.repository import JobModel
from omnexa.domains.opportunities.models import OpportunityEvidenceModel, OpportunityModel
from omnexa.jobs.worker import JobWorker


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _create_test_org(session: AsyncSession) -> Organization:
    org_id = uuid4()
    org = Organization(id=org_id, name="Content Test Org", slug=f"content-org-{org_id.hex[:8]}")
    session.add(org)
    await session.commit()
    return org


async def _create_auth_headers(
    session: AsyncSession, async_client: AsyncClient, org: Organization
) -> dict[str, str]:
    email = f"user-{uuid4().hex[:8]}@example.com"
    reg_resp = await async_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Content Tester"},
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
# 1. Grounding & Citation Verification Tests
# =============================================================================


def test_extract_claims():
    """Verify clean sentence and claim extraction from markdown."""
    markdown = """
    # Advanced SEO Optimization

    Search engine rankings depend heavily on crawlability and internal link graph health.
    Broken redirects degrade indexation efficiency by up to 35 percent.

    - Bullet point claim about page latency.
    - Another factual observation on Core Web Vitals.
    """
    claims = extract_claims(markdown)
    assert len(claims) >= 3
    assert any("Search engine rankings" in c for c in claims)
    assert any("Broken redirects degrade" in c for c in claims)


def test_grounding_evaluation_fully_grounded():
    """Verify claims matching evidence return grounded status and high confidence."""
    text = (
        "Search engine rankings depend heavily on crawlability and internal link graph health. "
        "Broken redirects degrade indexation efficiency by up to 35 percent."
    )
    evidence = [
        {
            "source_domain": "seo",
            "source_title": "Technical SEO Audit",
            "source_excerpt": "Search engine rankings depend heavily on crawlability and internal link graph health.",
        },
        {
            "source_domain": "seo",
            "source_title": "Redirect Analysis",
            "source_excerpt": "Broken redirects degrade indexation efficiency by up to 35 percent.",
        },
    ]

    res = evaluate_text_grounding(text, evidence)
    assert res.grounding_score >= 0.85
    assert res.grounded_status == "grounded"
    assert res.grounded_claims_count == 2
    assert res.ungrounded_claims_count == 0


def test_grounding_evaluation_ungrounded_claims():
    """Verify fabricated or unsupported claims are detected and flagged."""
    text = (
        "Quantum computing will render all standard web crawlers completely obsolete by tomorrow. "
        "Our product is guaranteed to generate ten million dollars automatically without effort."
    )
    evidence = [
        {
            "source_domain": "seo",
            "source_title": "Basic SEO Report",
            "source_excerpt": "Title tags should be under 60 characters long.",
        }
    ]

    res = evaluate_text_grounding(text, evidence)
    assert res.grounded_status in ("ungrounded", "partially_grounded")
    assert res.grounding_score < 0.5
    assert len(res.soundness_flags) > 0


# =============================================================================
# 2. Content Optimization & SEO Analysis Tests
# =============================================================================


def test_calculate_readability():
    """Verify readability calculation yields realistic scores."""
    simple_text = "The cat sat on the mat. It was a sunny day and the dog barked happily."
    score, data = calculate_readability(simple_text)
    assert score > 60.0
    assert data["word_count"] > 0

    dense_text = (
        "Incomprehensibility characteristics notwithstanding, counterrevolutionary institutionalization "
        "disproportionately exacerbates multidimensional organizational dysfunctionalities."
    )
    dense_score, dense_data = calculate_readability(dense_text)
    assert dense_score < score


def test_evaluate_keywords_and_density():
    """Verify primary and secondary keyword presence, density, and over-optimization alerts."""
    text = (
        "Enterprise cloud migration requires strategic planning. "
        "A successful enterprise cloud migration reduces infrastructure expenses."
    )
    score, data, recs = evaluate_keywords(
        text,
        primary_keywords=["enterprise cloud migration"],
        secondary_keywords=["infrastructure expenses", "cost optimization"],
    )
    assert data["primary_coverage"] == 1
    assert data["secondary_coverage"] == 1
    assert score > 60.0


def test_optimize_content_full_pipeline():
    """Verify composite optimization scoring and recommendation generation."""
    markdown = """
    # Comprehensive Cloud Migration Guide

    ## Strategic Migration Planning
    Enterprise cloud migration involves evaluating existing infrastructure expenses.

    ## Execution Best Practices
    - Audit all legacy services
    - Set up automated monitoring
    """
    res = optimize_content(
        markdown,
        primary_keywords=["cloud migration"],
        secondary_keywords=["legacy services"],
        target_intent="informational",
        target_word_count=50,
        citation_count=1,
    )
    assert res.overall_score > 50.0
    assert res.readability_score > 0.0
    assert res.structure_score > 0.0
    assert isinstance(res.recommendations, list)


# =============================================================================
# 3. Content Brief & Grounded Draft Service Tests
# =============================================================================


@pytest.mark.asyncio
async def test_content_brief_crud(session: AsyncSession):
    """Test full CRUD operations on Content Brief."""
    org = await _create_test_org(session)
    service = ContentService(session)

    brief_create = ContentBriefCreate(
        title="Ultimate Guide to Multi-Tenant Databases",
        topic="Multi-Tenant Architecture",
        target_audience="Software Architects",
        target_intent="informational",
        primary_keywords=["multi-tenant database", "tenant isolation"],
        secondary_keywords=["row-level security", "schema separation"],
        target_word_count=2000,
        outline=[
            {"section_title": "Introduction", "level": 1, "key_points": ["What is multi-tenancy?"]},
            {
                "section_title": "Design Patterns",
                "level": 2,
                "key_points": ["Shared DB, Shared Schema"],
            },
        ],
        key_takeaways=["Isolate tenants at query layer", "Encrypt sensitive fields"],
    )

    brief = await service.create_brief(org.id, brief_create)
    assert brief.title == brief_create.title
    assert brief.target_word_count == 2000

    # Read
    fetched = await service.get_brief(org.id, brief.id)
    assert fetched is not None
    assert fetched.topic == "Multi-Tenant Architecture"

    # List
    listed = await service.list_briefs(org.id)
    assert listed.total >= 1
    assert any(b.id == brief.id for b in listed.items)

    # Update
    updated = await service.update_brief(
        org.id, brief.id, ContentBriefUpdate(target_word_count=2500, status="approved")
    )
    assert updated is not None
    assert updated.target_word_count == 2500
    assert updated.status == "approved"

    # Delete
    deleted = await service.delete_brief(org.id, brief.id)
    assert deleted is True
    assert await service.get_brief(org.id, brief.id) is None


@pytest.mark.asyncio
async def test_compile_brief_from_opportunity(session: AsyncSession):
    """Test generating a grounded content brief from an existing opportunity."""
    org = await _create_test_org(session)
    service = ContentService(session)

    opp = OpportunityModel(
        organization_id=org.id,
        kind="content",
        title="Create Comprehensive Headless CMS Comparison Guide",
        rationale="High search volume gap identified with low competitor coverage.",
        dedupe_key=f"opp-content-{uuid4().hex[:8]}",
        affected_entities=[
            "headless cms comparison",
            "decoupled cms",
            "https://rival.com/cms-guide",
        ],
        composite_score=85.0,
    )
    session.add(opp)
    await session.flush()

    ev1 = OpportunityEvidenceModel(
        organization_id=org.id,
        opportunity_id=opp.id,
        source_domain="competitor",
        source_id="comp-gap-123",
        finding_type="keyword_gap_high_volume",
        metrics={"volume": 12000, "difficulty": 35},
    )
    session.add(ev1)
    await session.commit()

    brief = await service.compile_brief_from_opportunity(
        org.id,
        opp.id,
        target_audience="Engineering Leaders & CTOs",
        tone="authoritative",
        target_word_count=2200,
    )
    assert brief.opportunity_id == opp.id
    assert "Headless CMS" in brief.title or "Comparison" in brief.title
    assert len(brief.primary_keywords) > 0
    assert len(brief.outline) > 0
    assert "https://rival.com/cms-guide" in brief.competitor_urls
    assert len(brief.key_takeaways) > 0


@pytest.mark.asyncio
async def test_grounded_draft_generation_with_citations_and_approval(session: AsyncSession):
    """Test grounded draft creation, citation attachment, and per-item approval flow."""
    org = await _create_test_org(session)
    service = ContentService(session)

    # 1. Create Brief
    brief_create = ContentBriefCreate(
        title="Zero-Trust Security Architecture Guide",
        topic="Zero-Trust Security",
        target_audience="Security Engineers",
        target_intent="informational",
        primary_keywords=["zero trust security", "least privilege access"],
        secondary_keywords=["identity provider", "mfa"],
        target_word_count=1500,
        outline=[
            {"section_title": "Introduction", "level": 1, "key_points": ["Core principles"]},
            {
                "section_title": "Key Findings & Strategic Analysis",
                "level": 2,
                "key_points": ["Evidence review"],
            },
        ],
        key_takeaways=["Never trust, always verify"],
    )
    brief = await service.create_brief(org.id, brief_create)

    # 2. Generate Draft via service
    gen_req = GenerateDraftRequest(
        brief_id=brief.id,
        custom_instructions="Include clear section headings and citations.",
        model_role="reasoning",
    )
    draft = await service.generate_grounded_draft(org.id, gen_req)
    assert draft.version == 1
    assert draft.word_count > 0
    assert draft.brief_id == brief.id
    assert len(draft.citations) > 0

    # 3. Add explicit citation
    cit_create = ContentCitationCreate(
        source_domain="seo",
        source_id="seo-page-999",
        source_title="Security Audit Report",
        source_url="https://security.omnexa.com/audit",
        source_excerpt="Zero-trust policies decreased attack surface by 78 percent.",
        claim_text="Zero-trust policies decreased attack surface by 78 percent.",
        anchor_location="Key Findings & Strategic Analysis",
    )
    cit = await service.add_citation(org.id, draft.id, cit_create)
    assert cit.source_domain == "seo"
    # Citations are unverified by default until checked against source.
    assert cit.is_verified is False

    # 4. Record Approval Decision
    user = User(
        id=uuid4(),
        email=f"approver-{uuid4().hex[:8]}@example.com",
        password_hash="hashed_password_dummy",
        is_active=True,
    )
    session.add(user)
    await session.commit()

    appr_payload = ContentApprovalCreate(
        decision="approved",
        reason="All claims verified against security telemetry.",
        feedback_notes="Ready for publication.",
    )
    approval = await service.decide_draft(org.id, draft.id, user.id, appr_payload)
    assert approval.decision == "approved"
    assert approval.decided_by == user.id

    # Verify draft status updated to approved
    updated_draft = await service.get_draft(org.id, draft.id)
    assert updated_draft is not None
    assert updated_draft.status == "approved"


# =============================================================================
# 4. Multi-Tenant Isolation Tests
# =============================================================================


@pytest.mark.asyncio
async def test_content_tenant_isolation(session: AsyncSession):
    """Verify strict tenant boundaries across briefs, drafts, citations, and approvals."""
    org_a = await _create_test_org(session)
    org_b = await _create_test_org(session)

    service = ContentService(session)

    # Org A creates brief and draft
    brief_a = await service.create_brief(
        org_a.id,
        ContentBriefCreate(
            title="Confidential Org A Playbook",
            topic="Org A Strategy",
            target_audience="Internal Staff",
        ),
    )
    draft_a = await service.create_draft(
        org_a.id,
        ContentDraftCreate(
            brief_id=brief_a.id,
            title="Confidential Org A Playbook",
            body_markdown="# Org A Strategy\n\nTop secret operational insights.",
        ),
    )

    # Org B attempts to read Org A's brief
    assert await service.get_brief(org_b.id, brief_a.id) is None

    # Org B attempts to read Org A's draft
    assert await service.get_draft(org_b.id, draft_a.id) is None

    # Org B list briefs returns only Org B items
    listed_b = await service.list_briefs(org_b.id)
    assert not any(b.id == brief_a.id for b in listed_b.items)

    # Org B attempts to delete Org A's brief
    deleted = await service.delete_brief(org_b.id, brief_a.id)
    assert deleted is False
    assert await service.get_brief(org_a.id, brief_a.id) is not None


# =============================================================================
# 5. Background Worker Job Processing Tests
# =============================================================================


@pytest.mark.asyncio
async def test_worker_content_jobs(session: AsyncSession):
    """Verify worker execution for content.generate_brief, generate_draft, grounding, optimize."""
    org = await _create_test_org(session)

    # Setup opportunity
    opp = OpportunityModel(
        organization_id=org.id,
        kind="content",
        title="Target Long-Tail LLM Benchmarking Queries",
        rationale="Search volume spike on LLM latency benchmarks.",
        dedupe_key=f"opp-worker-{uuid4().hex[:8]}",
        affected_entities=["llm latency benchmarks", "model throughput evaluation"],
        composite_score=90.0,
    )
    session.add(opp)
    await session.commit()

    worker = JobWorker(session_factory=lambda: session)

    # 1. Test content.generate_brief job
    brief_job = JobModel(
        organization_id=org.id,
        type="content.generate_brief",
        payload={"opportunity_id": str(opp.id), "tone": "authoritative"},
    )
    brief_res = await worker._execute(session, brief_job, None)
    assert "brief_id" in brief_res
    brief_id = UUID(brief_res["brief_id"])

    # 2. Test content.generate_draft job
    draft_job = JobModel(
        organization_id=org.id,
        type="content.generate_draft",
        payload={"brief_id": str(brief_id)},
    )
    draft_res = await worker._execute(session, draft_job, None)
    assert "draft_id" in draft_res
    draft_id = UUID(draft_res["draft_id"])
    assert draft_res["word_count"] > 0

    # 3. Test content.evaluate_grounding job
    ground_job = JobModel(
        organization_id=org.id,
        type="content.evaluate_grounding",
        payload={"draft_id": str(draft_id)},
    )
    ground_res = await worker._execute(session, ground_job, None)
    assert "grounding_score" in ground_res
    assert "grounded_status" in ground_res

    # 4. Test content.optimize job
    opt_job = JobModel(
        organization_id=org.id,
        type="content.optimize",
        payload={"draft_id": str(draft_id)},
    )
    opt_res = await worker._execute(session, opt_job, None)
    assert "overall_score" in opt_res
    assert opt_res["overall_score"] > 0.0


# =============================================================================
# 6. REST API Endpoints Integration Tests
# =============================================================================


@pytest.mark.asyncio
async def test_content_api_lifecycle(session: AsyncSession, async_client: AsyncClient):
    """Test full HTTP API lifecycle for content briefs, drafts, citations, optimization, and approvals."""
    org = await _create_test_org(session)
    headers = await _create_auth_headers(session, async_client, org)

    # 1. Create Brief via API
    brief_payload = {
        "title": "API-First Engineering Principles",
        "topic": "API Strategy",
        "target_audience": "API Developers",
        "target_intent": "informational",
        "primary_keywords": ["api design", "openapi schema"],
        "secondary_keywords": ["contract testing", "rest api"],
        "target_word_count": 1800,
        "outline": [
            {
                "section_title": "Contract First",
                "level": 1,
                "key_points": ["Single source of truth"],
            }
        ],
        "key_takeaways": ["Generate contracts from code", "Block schema drift in CI"],
    }
    create_brief_resp = await async_client.post(
        "/api/v1/content/briefs",
        json=brief_payload,
        headers=headers,
    )
    assert create_brief_resp.status_code == 201, create_brief_resp.text
    brief_data = create_brief_resp.json()
    brief_id = brief_data["id"]

    # 2. Get Brief
    get_brief_resp = await async_client.get(f"/api/v1/content/briefs/{brief_id}", headers=headers)
    assert get_brief_resp.status_code == 200
    assert get_brief_resp.json()["title"] == "API-First Engineering Principles"

    # 3. List Briefs
    list_briefs_resp = await async_client.get("/api/v1/content/briefs", headers=headers)
    assert list_briefs_resp.status_code == 200
    assert list_briefs_resp.json()["total"] >= 1

    # 4. Generate Grounded Draft via API
    gen_draft_resp = await async_client.post(
        "/api/v1/content/drafts/generate",
        json={
            "brief_id": brief_id,
            "custom_instructions": "Ensure structured markdown with headings.",
            "model_role": "reasoning",
        },
        headers=headers,
    )
    assert gen_draft_resp.status_code == 201, gen_draft_resp.text
    draft_data = gen_draft_resp.json()
    draft_id = draft_data["id"]
    assert draft_data["word_count"] > 0

    # 5. Add Citation via API
    cit_resp = await async_client.post(
        f"/api/v1/content/drafts/{draft_id}/citations",
        json={
            "source_domain": "seo",
            "source_id": "gsc-query-456",
            "source_title": "Search Console API Queries",
            "source_excerpt": "API design queries grew by 140% year over year.",
            "claim_text": "API design queries grew by 140% year over year.",
            "anchor_location": "Contract First",
        },
        headers=headers,
    )
    assert cit_resp.status_code == 201, cit_resp.text

    # 6. List Citations
    list_cit_resp = await async_client.get(
        f"/api/v1/content/drafts/{draft_id}/citations", headers=headers
    )
    assert list_cit_resp.status_code == 200
    assert len(list_cit_resp.json()) >= 1

    # 7. Evaluate Grounding via API
    ground_resp = await async_client.post(
        "/api/v1/content/grounding/evaluate",
        json={"draft_id": draft_id},
        headers=headers,
    )
    assert ground_resp.status_code == 200
    assert "grounding_score" in ground_resp.json()

    # 8. Evaluate Optimization via API
    opt_resp = await async_client.post(
        "/api/v1/content/optimization/evaluate",
        json={"draft_id": draft_id},
        headers=headers,
    )
    assert opt_resp.status_code == 200
    assert "overall_score" in opt_resp.json()

    # 9. Record Approval Gate Decision via API
    appr_resp = await async_client.post(
        f"/api/v1/content/drafts/{draft_id}/approve",
        json={
            "decision": "approved",
            "reason": "Technical accuracy verified and citations confirmed.",
            "feedback_notes": "Publish to blog and documentation.",
        },
        headers=headers,
    )
    assert appr_resp.status_code == 200, appr_resp.text
    assert appr_resp.json()["decision"] == "approved"

    # Verify Draft Status is now approved
    get_draft_resp = await async_client.get(f"/api/v1/content/drafts/{draft_id}", headers=headers)
    assert get_draft_resp.status_code == 200
    assert get_draft_resp.json()["status"] == "approved"
