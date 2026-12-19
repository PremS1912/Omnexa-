"""Tests for Phase 20: Competitor & Market Intelligence."""

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization
from omnexa.domains.competitor.schemas import (
    CompetitorCreateRequest,
    CompetitorKeywordRankingCreateRequest,
    CompetitorKeywordRankingItem,
    CompetitorUpdateRequest,
    DetectSignalsRequest,
    MarketCreateRequest,
)
from omnexa.domains.competitor.service import CompetitorService
from omnexa.domains.seo.models import SEOMetricObservationModel


async def _create_org(session: AsyncSession) -> UUID:
    org_id = uuid4()
    org = Organization(id=org_id, name="Test Org", slug=f"test-org-{org_id.hex[:8]}")
    session.add(org)
    await session.flush()
    return org_id


# ============================================================================
# 1. Competitor Service & Repository Tests
# ============================================================================


@pytest.mark.asyncio
async def test_competitor_crud(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    # 1. Create competitor
    created = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(
            domain="https://Acme-Competitor.com/blog",
            name="Acme Corp",
            description="Main market rival",
            target_markets=["US", "EU"],
            metadata_json={"tier": 1},
        ),
    )
    assert created.domain == "acme-competitor.com"
    assert created.name == "Acme Corp"
    assert created.status == "active"
    assert created.target_markets == ["US", "EU"]

    # 2. Get competitor
    fetched = await service.get_competitor(org_id, created.id)
    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.domain == "acme-competitor.com"

    # 3. List competitors
    comp_list = await service.list_competitors(org_id)
    assert comp_list.total == 1
    assert comp_list.items[0].id == created.id

    # 4. Update competitor
    updated = await service.update_competitor(
        org_id,
        created.id,
        CompetitorUpdateRequest(name="Acme Global", status="paused"),
    )
    assert updated is not None
    assert updated.name == "Acme Global"
    assert updated.status == "paused"

    # 5. Delete competitor
    deleted = await service.delete_competitor(org_id, created.id)
    assert deleted is True
    assert await service.get_competitor(org_id, created.id) is None


@pytest.mark.asyncio
async def test_competitor_tenant_isolation(session: AsyncSession) -> None:
    org_a = await _create_org(session)
    org_b = await _create_org(session)
    service = CompetitorService(session)

    comp_a = await service.create_competitor(
        org_a,
        CompetitorCreateRequest(domain="rival-a.com", name="Rival A"),
    )

    # Org B should not see Org A's competitor
    assert await service.get_competitor(org_b, comp_a.id) is None
    comp_b_list = await service.list_competitors(org_b)
    assert comp_b_list.total == 0

    # Org B cannot delete Org A's competitor
    deleted = await service.delete_competitor(org_b, comp_a.id)
    assert deleted is False
    assert await service.get_competitor(org_a, comp_a.id) is not None


# ============================================================================
# 2. Market Service & Repository Tests
# ============================================================================


@pytest.mark.asyncio
async def test_market_crud_and_isolation(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    other_org = await _create_org(session)
    service = CompetitorService(session)

    # 1. Create market
    market = await service.create_market(
        org_id,
        MarketCreateRequest(
            name="US Enterprise SaaS",
            market_key="US-Enterprise-SaaS",
            region="US",
            language="en",
            industry="Software",
            target_keywords=["ai agent", "seo platform", "growth ops"],
            competitor_ids=[],
        ),
    )
    assert market.market_key == "us-enterprise-saas"
    assert market.region == "US"
    assert len(market.target_keywords) == 3

    # 2. List markets
    markets_list = await service.list_markets(org_id)
    assert markets_list.total == 1
    assert markets_list.items[0].id == market.id

    # 3. Tenant isolation
    assert await service.get_market(other_org, market.id) is None
    other_list = await service.list_markets(other_org)
    assert other_list.total == 0

    # 4. Update & Delete


# ============================================================================
# 3. Keyword Ranking Ingestion & Gap Analysis
# ============================================================================


@pytest.mark.asyncio
async def test_keyword_rankings_and_gap_analysis(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    # 1. Create competitor
    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="marketrival.com", name="Market Rival"),
    )

    # 2. Ingest competitor keyword rankings
    rankings_payload = CompetitorKeywordRankingCreateRequest(
        rankings=[
            CompetitorKeywordRankingItem(
                keyword="growth software",
                position=2.0,
                search_volume=1200,
                difficulty=45.0,
                url="https://marketrival.com/growth-software",
                time_bucket="2026-09",
                source="serp",
            ),
            CompetitorKeywordRankingItem(
                keyword="seo automation",
                position=8.0,
                search_volume=800,
                difficulty=50.0,
                url="https://marketrival.com/seo-auto",
                time_bucket="2026-09",
                source="serp",
            ),
            CompetitorKeywordRankingItem(
                keyword="workflow engine",
                position=15.0,
                search_volume=300,
                difficulty=20.0,
                time_bucket="2026-09",
            ),
        ]
    )
    recorded = await service.record_keyword_rankings(org_id, comp.id, rankings_payload)
    assert len(recorded) == 3
    assert recorded[0].keyword == "growth software"

    # Verify competitor metrics summary was updated
    updated_comp = await service.get_competitor(org_id, comp.id)
    assert updated_comp is not None
    assert updated_comp.metrics_summary["organic_keywords_count"] == 3
    assert updated_comp.metrics_summary["average_position"] > 0
    assert updated_comp.metrics_summary["estimated_monthly_traffic"] > 0

    # 3. Seed organization's own ranking observations
    org_obs = [
        SEOMetricObservationModel(
            organization_id=org_id,
            entity_type="query",
            entity_id="seo automation",
            metric="position",
            value=2.0,
            time_bucket="2026-09",
            source="google_search_console",
            confidence=1.0,
        ),
        SEOMetricObservationModel(
            organization_id=org_id,
            entity_type="query",
            entity_id="workflow engine",
            metric="position",
            value=25.0,
            time_bucket="2026-09",
            source="google_search_console",
            confidence=1.0,
        ),
    ]
    for o in org_obs:
        session.add(o)
    await session.flush()

    # 4. Run keyword gap analysis
    gap_result = await service.analyze_keyword_gaps(org_id)
    assert gap_result.summary.total_keywords_analyzed >= 3

    gaps_by_kw = {g.keyword: g for g in gap_result.gaps}
    assert "growth software" in gaps_by_kw
    assert gaps_by_kw["growth software"].gap_type == "missing_keywords"
    assert gaps_by_kw["growth software"].opportunity_score > 0
    assert "seo automation" in gaps_by_kw
    assert gaps_by_kw["seo automation"].gap_type == "strong_keywords"
    assert "workflow engine" in gaps_by_kw
    assert gaps_by_kw["workflow engine"].gap_type == "weak_keywords"


# ============================================================================
# 4. Content Gap Analysis, Share of Voice, Benchmarking & Signals Tests
# ============================================================================


@pytest.mark.asyncio
async def test_content_gap_analysis(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="leadcompetitor.com", name="Lead Competitor"),
    )

    # Seed rankings to derive topics
    await service.record_keyword_rankings(
        org_id,
        comp.id,
        CompetitorKeywordRankingCreateRequest(
            rankings=[
                CompetitorKeywordRankingItem(
                    keyword="enterprise lead scoring",
                    position=1.0,
                    search_volume=500,
                    difficulty=30.0,
                    time_bucket="2026-09",
                )
            ]
        ),
    )

    content_gaps = await service.analyze_content_gaps(org_id, comp.id)
    assert content_gaps.total_gaps_found >= 1
    assert any("Lead Scoring" in g.topic for g in content_gaps.content_gaps)


@pytest.mark.asyncio
async def test_market_share_of_voice_and_benchmarking(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    # 1. Create competitor and market
    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="cloudtop.com", name="Cloud Top"),
    )
    market = await service.create_market(
        org_id,
        MarketCreateRequest(
            name="Cloud Sector",
            market_key="cloud-sector",
            target_keywords=["cloud crm", "sales platform"],
        ),
    )

    # 2. Add rankings for competitor
    await service.record_keyword_rankings(
        org_id,
        comp.id,
        CompetitorKeywordRankingCreateRequest(
            rankings=[
                CompetitorKeywordRankingItem(
                    keyword="cloud crm",
                    position=1.0,
                    search_volume=1000,
                    difficulty=40.0,
                    time_bucket="2026-09",
                )
            ]
        ),
    )

    # 3. Share of Voice
    sov = await service.calculate_market_share_of_voice(org_id, market.id)
    assert sov.market_id == market.id
    assert len(sov.domains) >= 2
    total_sov = sum(d.share_of_voice_pct for d in sov.domains)
    assert abs(total_sov - 100.0) < 1.0

    # 4. Benchmarking
    benchmark = await service.get_competitor_benchmark(org_id)
    assert len(benchmark.benchmark_items) >= 2
    assert any(b.is_organization for b in benchmark.benchmark_items)
    assert any(b.domain == "cloudtop.com" for b in benchmark.benchmark_items)


@pytest.mark.asyncio
async def test_market_signals_detection_and_worker(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    # 1. Create competitor with strong ranking
    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="fastthreat.com", name="Fast Threat"),
    )
    await service.record_keyword_rankings(
        org_id,
        comp.id,
        CompetitorKeywordRankingCreateRequest(
            rankings=[
                CompetitorKeywordRankingItem(
                    keyword="enterprise analytics ai",
                    position=2.0,
                    search_volume=2500,
                    difficulty=35.0,
                    time_bucket="2026-09",
                )
            ]
        ),
    )

    # 2. Detect signals
    signals = await service.detect_market_signals(org_id, DetectSignalsRequest())
    assert len(signals) >= 1
    assert any(s.signal_type == "new_ranking_threat" for s in signals)


# ============================================================================
# 5. REST API Endpoints Tests
# ============================================================================


@pytest.mark.asyncio
async def test_competitors_and_markets_api_lifecycle(async_client: AsyncClient) -> None:
    # 1. Register test user and retrieve token
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"comp_user_{uuid4().hex[:6]}@example.com",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. POST /api/v1/competitors
    res = await async_client.post(
        "/api/v1/competitors",
        json={
            "domain": "alpha-competitor.com",
            "name": "Alpha Competitor",
            "target_markets": ["Global"],
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    comp_data = res.json()
    comp_id = comp_data["id"]
    assert comp_data["domain"] == "alpha-competitor.com"

    # 3. GET /api/v1/competitors
    res = await async_client.get("/api/v1/competitors", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["total"] >= 1

    # 4. POST /api/v1/competitors/{id}/rankings
    res = await async_client.post(
        f"/api/v1/competitors/{comp_id}/rankings",
        json={
            "rankings": [
                {
                    "keyword": "best crm for sales",
                    "position": 3.0,
                    "search_volume": 1500,
                    "difficulty": 40.0,
                    "time_bucket": "2026-09",
                }
            ]
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    assert len(res.json()) == 1

    # 5. GET /api/v1/competitors/{id}/rankings
    res = await async_client.get(f"/api/v1/competitors/{comp_id}/rankings", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["total"] == 1

    # 6. GET /api/v1/competitors/keyword-gaps
    res = await async_client.get("/api/v1/competitors/keyword-gaps", headers=auth_headers)
    assert res.status_code == 200
    assert "gaps" in res.json()

    # 7. GET /api/v1/competitors/benchmark
    res = await async_client.get("/api/v1/competitors/benchmark", headers=auth_headers)
    assert res.status_code == 200
    assert len(res.json()["benchmark_items"]) >= 2

    # 8. GET /api/v1/competitors/{id}/content-gaps
    res = await async_client.get(
        f"/api/v1/competitors/{comp_id}/content-gaps", headers=auth_headers
    )
    assert res.status_code == 200
    assert "content_gaps" in res.json()

    # 9. POST /api/v1/markets
    res = await async_client.post(
        "/api/v1/markets",
        json={
            "name": "European Tech",
            "market_key": "eu-tech",
            "region": "EU",
            "language": "en",
            "target_keywords": ["tech platform", "saas europe"],
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    market_data = res.json()
    market_id = market_data["id"]
    assert market_data["market_key"] == "eu-tech"

    # 10. GET /api/v1/markets
    res = await async_client.get("/api/v1/markets", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["total"] >= 1

    # 11. GET /api/v1/markets/{id}/share-of-voice
    res = await async_client.get(
        f"/api/v1/markets/{market_id}/share-of-voice", headers=auth_headers
    )
    assert res.status_code == 200
    assert "domains" in res.json()

    # 12. POST /api/v1/markets/detect-signals
    res = await async_client.post(
        "/api/v1/markets/detect-signals",
        json={"market_id": market_id},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert isinstance(res.json(), list)

    # 13. GET /api/v1/markets/signals
    res = await async_client.get("/api/v1/markets/signals", headers=auth_headers)
    assert res.status_code == 200
    assert "items" in res.json()

    # 14. DELETE /api/v1/markets/{id}
    res = await async_client.delete(f"/api/v1/markets/{market_id}", headers=auth_headers)
    assert res.status_code == 204

    # 15. DELETE /api/v1/competitors/{id}
    res = await async_client.delete(f"/api/v1/competitors/{comp_id}", headers=auth_headers)


# ============================================================================
# 6. Additional Edge Case & Validation Tests
# ============================================================================


@pytest.mark.asyncio
async def test_competitor_domain_cleaning_and_duplicates(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    # First creation with complex URL
    comp1 = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(
            domain="https://WWW.Subdomain.Competitor.COM:8080/features/overview?ref=google",
            name="Sub Competitor",
        ),
    )
    assert comp1.domain == "www.subdomain.competitor.com"

    # Second creation with same domain returns existing entity idempotently
    comp2 = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(
            domain="http://www.subdomain.competitor.com/",
            name="Duplicate Competitor Name",
        ),
    )
    assert comp2.id == comp1.id


@pytest.mark.asyncio
async def test_keyword_gap_filters(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)

    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="filtercomp.com", name="Filter Comp"),
    )

    await service.record_keyword_rankings(
        org_id,
        comp.id,
        CompetitorKeywordRankingCreateRequest(
            rankings=[
                CompetitorKeywordRankingItem(
                    keyword="low volume kw",
                    position=3.0,
                    search_volume=50,
                    difficulty=20.0,
                    time_bucket="2026-09",
                ),
                CompetitorKeywordRankingItem(
                    keyword="high difficulty kw",
                    position=2.0,
                    search_volume=5000,
                    difficulty=95.0,
                    time_bucket="2026-09",
                ),
                CompetitorKeywordRankingItem(
                    keyword="target golden kw",
                    position=4.0,
                    search_volume=2000,
                    difficulty=30.0,
                    time_bucket="2026-09",
                ),
            ]
        ),
    )

    # Filter with min_search_volume = 1000 and max_difficulty = 50.0
    filtered_gaps = await service.analyze_keyword_gaps(
        org_id, min_search_volume=1000, max_difficulty=50.0
    )
    keywords = [g.keyword for g in filtered_gaps.gaps]
    assert "target golden kw" in keywords
    assert "low volume kw" not in keywords
    assert "high difficulty kw" not in keywords


@pytest.mark.asyncio
async def test_nonexistent_entity_errors(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = CompetitorService(session)
    fake_id = uuid4()

    # Ranking for non-existent competitor raises ValueError
    with pytest.raises(ValueError, match="Competitor not found"):
        await service.record_keyword_rankings(
            org_id,
            fake_id,
            CompetitorKeywordRankingCreateRequest(
                rankings=[
                    CompetitorKeywordRankingItem(
                        keyword="test",
                        position=1.0,
                        time_bucket="2026-09",
                    )
                ]
            ),
        )

    # Content gap for non-existent competitor raises ValueError
    with pytest.raises(ValueError, match="Competitor not found"):
        await service.analyze_content_gaps(org_id, fake_id)

    # Share of voice for non-existent market raises ValueError
    with pytest.raises(ValueError, match="Market not found"):
        await service.calculate_market_share_of_voice(org_id, fake_id)


@pytest.mark.asyncio
async def test_benchmark_unmeasured_metrics_are_none_not_fabricated(
    session: AsyncSession,
) -> None:
    """Scope A #3: no invented benchmark metrics or placeholder domain."""
    org_id = await _create_org(session)
    service = CompetitorService(session)
    comp = await service.create_competitor(
        org_id,
        CompetitorCreateRequest(domain="unmeasured.example.com", name="Unmeasured"),
    )
    benchmark = await service.get_competitor_benchmark(org_id)
    assert benchmark.organization_domain is None
    org_item = next(b for b in benchmark.benchmark_items if b.is_organization)
    assert org_item.domain is None
    assert org_item.seo_technical_score is None
    assert org_item.average_response_time_ms is None
    assert org_item.total_indexed_pages is None
    assert org_item.total_organic_keywords is None
    assert org_item.estimated_monthly_traffic is None
    assert org_item.average_position is None
    assert org_item.authority_score is None
    comp_item = next(b for b in benchmark.benchmark_items if b.competitor_id == comp.id)
    assert comp_item.seo_technical_score is None
    assert comp_item.average_position is None
    assert comp_item.authority_score is None
    assert comp_item.estimated_monthly_traffic is None
