"""Tests for Phase 21: Trend Intelligence (Global Trending Topics Radar)."""

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization
from omnexa.domains.trends.schemas import (
    TrendClusterCreateRequest,
    TrendClusterUpdateRequest,
    TrendSignalBatchIngestRequest,
    TrendSignalCreateRequest,
    TrendWatchlistCreateRequest,
    TrendWatchlistUpdateRequest,
)
from omnexa.domains.trends.service import TrendService
from omnexa.jobs.worker import JobWorker


async def _create_org(session: AsyncSession) -> UUID:
    org_id = uuid4()
    org = Organization(id=org_id, name="Test Org", slug=f"test-org-{org_id.hex[:8]}")
    session.add(org)
    await session.flush()
    return org_id


# ============================================================================
# 1. Trend Signals & Ingestion Tests
# ============================================================================


@pytest.mark.asyncio
async def test_signal_ingestion_and_clustering(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = TrendService(session)

    # 1. Ingest single signal
    sig1 = await service.ingest_signal(
        org_id,
        TrendSignalCreateRequest(
            topic="Autonomous AI Agents",
            region="US",
            language="en",
            source="google_trends",
            raw_volume=1200.0,
            audience="developers",
            time_bucket="2026-W37",
            raw_metadata={"query_type": "rising"},
        ),
    )
    assert sig1.topic == "Autonomous AI Agents"
    assert sig1.topic_key == "autonomous-ai-agents"
    assert sig1.region == "US"
    assert sig1.language == "en"
    assert sig1.source == "google_trends"
    assert sig1.raw_volume == 1200.0

    # 2. Batch ingest signals
    batch_res = await service.batch_ingest_signals(
        org_id,
        TrendSignalBatchIngestRequest(
            signals=[
                TrendSignalCreateRequest(
                    topic="Autonomous AI Agents",
                    region="US",
                    language="en",
                    source="social",
                    raw_volume=2400.0,
                    time_bucket="2026-W38",
                ),
                TrendSignalCreateRequest(
                    topic="AI Agents Platform",
                    region="US",
                    language="en",
                    source="news",
                    raw_volume=1800.0,
                    time_bucket="2026-W38",
                ),
            ]
        ),
    )
    assert len(batch_res) == 2

    # 3. List signals
    sig_list = await service.list_signals(org_id, region="US", language="en")
    assert sig_list.total == 3

    # 4. Trigger auto-clustering
    clustered = await service.cluster_unassigned_signals(org_id)
    assert clustered >= 2

    clusters, total = await service.repo.list_clusters(org_id)
    assert total >= 1


# ============================================================================
# 2. Clusters CRUD & Momentum / Multidimensional Scoring Tests
# ============================================================================


@pytest.mark.asyncio
async def test_cluster_crud_and_scoring(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = TrendService(session)

    # 1. Manually create cluster
    cluster = await service.create_cluster(
        org_id,
        TrendClusterCreateRequest(
            name="Enterprise Vector Search",
            primary_topic="Enterprise Vector Search",
            aliases=["Vector Database", "Vector Indexing"],
            category="technology",
            metadata_json={"priority": "high"},
        ),
    )
    assert cluster.name == "Enterprise Vector Search"
    assert cluster.cluster_key == "enterprise-vector-search"
    assert "Vector Database" in cluster.aliases

    # 2. Ingest signals belonging to this cluster in two consecutive buckets
    await service.ingest_signal(
        org_id,
        TrendSignalCreateRequest(
            topic="Enterprise Vector Search",
            region="US",
            language="en",
            source="google_trends",
            raw_volume=500.0,
            time_bucket="2026-W37",
        ),
    )
    await service.ingest_signal(
        org_id,
        TrendSignalCreateRequest(
            topic="Enterprise Vector Search",
            region="US",
            language="en",
            source="google_trends",
            raw_volume=1500.0,
            time_bucket="2026-W38",
        ),
    )

    # 3. Compute and save scores for W38
    scores_count = await service.compute_and_save_scores(
        org_id, time_bucket="2026-W38", region="US", language="en"
    )
    assert scores_count >= 1

    # 4. Check cluster drilldown
    drilldown = await service.get_cluster_drilldown(org_id, cluster.id)
    assert drilldown is not None
    assert drilldown.current_score is not None
    assert drilldown.current_score.momentum_score >= 50.0
    assert drilldown.current_score.composite_score > 0.0
    assert "momentum" in drilldown.weights_breakdown

    # 5. Query Radar
    radar = await service.get_radar_view(
        org_id,
        view_type="global",
        time_bucket="2026-W38",
        region="US",
        language="en",
    )
    assert radar.total >= 1
    assert any(item.cluster_id == cluster.id for item in radar.items)

    # 6. Update cluster
    updated = await service.update_cluster(
        org_id,
        cluster.id,
        TrendClusterUpdateRequest(name="Enterprise Vector Search & AI", status="emerging"),
    )
    assert updated is not None
    assert updated.name == "Enterprise Vector Search & AI"
    assert updated.status == "emerging"

    # 7. Delete cluster
    del_res = await service.delete_cluster(org_id, cluster.id)
    assert del_res is True
    assert await service.get_cluster(org_id, cluster.id) is None


# ============================================================================
# 3. Watchlist Lifecycle Tests
# ============================================================================


@pytest.mark.asyncio
async def test_trend_watchlist_lifecycle(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = TrendService(session)

    # 1. Add item to watchlist
    wl_item = await service.add_to_watchlist(
        org_id,
        TrendWatchlistCreateRequest(
            topic_name="Next-Gen RAG Architecture",
            target_region="US",
            target_language="en",
            alert_threshold=75.0,
            notes="High priority trend for Q4 roadmap",
            tags=["ai", "architecture"],
        ),
    )
    assert wl_item.topic_name == "Next-Gen RAG Architecture"
    assert wl_item.alert_threshold == 75.0
    assert wl_item.is_active is True

    # 2. List watchlist
    wl_list = await service.list_watchlist(org_id, is_active=True)
    assert wl_list.total == 1
    assert wl_list.items[0].id == wl_item.id

    # 3. Update watchlist
    updated_wl = await service.update_watchlist_item(
        org_id,
        wl_item.id,
        TrendWatchlistUpdateRequest(alert_threshold=80.0, notes="Updated notes"),
    )
    assert updated_wl is not None
    assert updated_wl.alert_threshold == 80.0
    assert updated_wl.notes == "Updated notes"

    # 4. Delete watchlist item
    del_wl = await service.delete_watchlist_item(org_id, wl_item.id)
    assert del_wl is True
    assert len((await service.list_watchlist(org_id)).items) == 0


# ============================================================================
# 4. REST API Endpoints Lifecycle Tests
# ============================================================================


@pytest.mark.asyncio
async def test_trends_api_lifecycle(async_client: AsyncClient) -> None:
    # 1. Register test user and retrieve token
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"trend_user_{uuid4().hex[:6]}@example.com",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. POST /api/v1/trends/signals
    res = await async_client.post(
        "/api/v1/trends/signals",
        json={
            "topic": "Agentic Workflows",
            "region": "GLOBAL",
            "language": "en",
            "source": "industry_feed",
            "raw_volume": 3500.0,
            "audience": "enterprise",
            "time_bucket": "2026-W38",
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    sig_data = res.json()
    assert sig_data["topic"] == "Agentic Workflows"

    # 3. GET /api/v1/trends/signals
    res = await async_client.get("/api/v1/trends/signals", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["total"] >= 1

    # 4. POST /api/v1/trends/clusters
    res = await async_client.post(
        "/api/v1/trends/clusters",
        json={
            "name": "Agentic Workflows & Tool Use",
            "primary_topic": "Agentic Workflows",
            "aliases": ["AI Agentic Tools"],
            "category": "technology",
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    cluster_id = res.json()["id"]

    # 5. POST /api/v1/trends/cluster-and-score
    res = await async_client.post(
        "/api/v1/trends/cluster-and-score",
        json={"time_bucket": "2026-W38"},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"

    # 6. GET /api/v1/trends/radar
    res = await async_client.get(
        "/api/v1/trends/radar?view_type=global&time_bucket=2026-W38",
        headers=auth_headers,
    )
    assert res.status_code == 200
    radar_data = res.json()
    assert "items" in radar_data
    assert "weights" in radar_data

    # 7. GET /api/v1/trends/clusters/{cluster_id}/drilldown
    res = await async_client.get(
        f"/api/v1/trends/clusters/{cluster_id}/drilldown",
        headers=auth_headers,
    )
    assert res.status_code == 200
    drilldown_data = res.json()
    assert drilldown_data["cluster"]["id"] == cluster_id
    assert "sources_summary" in drilldown_data

    # 8. Watchlist API: POST, GET, PATCH, DELETE
    res = await async_client.post(
        "/api/v1/trends/watchlist",
        json={
            "topic_name": "Agentic Workflows",
            "cluster_id": cluster_id,
            "alert_threshold": 65.0,
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    wl_id = res.json()["id"]

    res = await async_client.get("/api/v1/trends/watchlist", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["total"] >= 1

    res = await async_client.patch(
        f"/api/v1/trends/watchlist/{wl_id}",
        json={"alert_threshold": 85.0},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["alert_threshold"] == 85.0

    res = await async_client.delete(f"/api/v1/trends/watchlist/{wl_id}", headers=auth_headers)
    assert res.status_code == 204


# ============================================================================
# 5. Multi-Tenant Isolation Tests
# ============================================================================


@pytest.mark.asyncio
async def test_trend_tenant_isolation(session: AsyncSession) -> None:
    org_a = await _create_org(session)
    org_b = await _create_org(session)
    service = TrendService(session)

    # 1. Org A creates cluster and signal
    cl_a = await service.create_cluster(
        org_a,
        TrendClusterCreateRequest(
            name="Org A Topic",
            primary_topic="Org A Topic",
        ),
    )
    sig_a = await service.ingest_signal(
        org_a,
        TrendSignalCreateRequest(
            topic="Org A Topic",
            region="US",
            language="en",
            source="feed_a",
            raw_volume=100.0,
        ),
    )
    wl_a = await service.add_to_watchlist(
        org_a,
        TrendWatchlistCreateRequest(topic_name="Org A Topic"),
    )

    # 2. Org B should not see Org A's data
    assert await service.get_cluster(org_b, cl_a.id) is None
    assert (await service.repo.get_signal(org_b, sig_a.id)) is None
    assert (await service.repo.get_watchlist_item(org_b, wl_a.id)) is None

    b_signals = await service.list_signals(org_b)
    assert b_signals.total == 0

    b_clusters = await service.list_clusters(org_b)
    assert b_clusters.total == 0

    b_watchlist = await service.list_watchlist(org_b)
    assert b_watchlist.total == 0


# ============================================================================
# 6. Worker Execution Tests
# ============================================================================


@pytest.mark.asyncio
async def test_trend_worker_jobs(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = TrendService(session)

    # Ingest signal
    await service.ingest_signal(
        org_id,
        TrendSignalCreateRequest(
            topic="LLM Reasoning Models",
            region="GLOBAL",
            language="en",
            source="benchmarks",
            raw_volume=5000.0,
            time_bucket="2026-W38",
        ),
    )

    # Execute JobWorker for trend.cluster_and_score
    from unittest.mock import MagicMock

    from omnexa.domains.jobs.repository import JobModel

    worker = JobWorker(session_factory=lambda: session)
    mock_job = MagicMock(spec=JobModel)
    mock_job.type = "trend.cluster_and_score"
    mock_job.organization_id = org_id
    mock_job.payload = {"time_bucket": "2026-W38"}

    result = await worker._execute(session, mock_job, None)
    assert result["time_bucket"] == "2026-W38"
    assert result["clusters_processed"] >= 1
    assert result["scores_calculated"] >= 1


# ============================================================================
# 7. Soundness Rules & Dimension Scoring Rigor Tests
# ============================================================================


@pytest.mark.asyncio
async def test_trend_soundness_rules_and_explainability(session: AsyncSession) -> None:
    org_id = await _create_org(session)
    service = TrendService(session)

    # 1. Ingest only 1 signal from 1 single source (should trigger sample size & single source soundness flags)
    await service.ingest_signal(
        org_id,
        TrendSignalCreateRequest(
            topic="Quantum Computing Chips",
            region="EU",
            language="en",
            source="tech_forum",
            raw_volume=50.0,
            time_bucket="2026-W38",
        ),
    )

    await service.compute_and_save_scores(
        org_id, time_bucket="2026-W38", region="EU", language="en"
    )

    clusters, _ = await service.repo.list_clusters(org_id)
    quantum_cluster = [c for c in clusters if c.cluster_key == "quantum-computing-chips"][0]

    drilldown = await service.get_cluster_drilldown(org_id, quantum_cluster.id)
    assert drilldown is not None
    assert "low_signal_sample_size" in drilldown.soundness_flags
    assert "single_source_observation" in drilldown.soundness_flags
    assert drilldown.sources_summary == {"tech_forum": 1}
    assert drilldown.current_score is not None
    assert drilldown.current_score.confidence <= 0.60


@pytest.mark.asyncio
async def test_trend_api_negative_and_validation_errors(async_client: AsyncClient) -> None:
    # 1. Register test user
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"trend_neg_{uuid4().hex[:6]}@example.com",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. Ingest signal with invalid negative volume (should fail validation 422)
    res = await async_client.post(
        "/api/v1/trends/signals",
        json={
            "topic": "Negative Volume Topic",
            "region": "US",
            "language": "en",
            "source": "test",
            "raw_volume": -10.0,
        },
        headers=auth_headers,
    )
    assert res.status_code == 422

    # 3. Get non-existent cluster (404)
    res = await async_client.get(
        f"/api/v1/trends/clusters/{uuid4()}",
        headers=auth_headers,
    )
    assert res.status_code == 404

    # 4. Update non-existent cluster (404)
    res = await async_client.patch(
        f"/api/v1/trends/clusters/{uuid4()}",
        json={"name": "Non Existent"},
        headers=auth_headers,
    )
    assert res.status_code == 404

    # 5. Delete non-existent cluster (404)
    res = await async_client.delete(
        f"/api/v1/trends/clusters/{uuid4()}",
        headers=auth_headers,
    )
    assert res.status_code == 404

    # 6. Delete non-existent watchlist (404)
    res = await async_client.delete(
        f"/api/v1/trends/watchlist/{uuid4()}",
        headers=auth_headers,
    )
    assert res.status_code == 404
