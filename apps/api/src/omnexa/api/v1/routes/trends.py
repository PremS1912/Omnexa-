"""Trend Intelligence API routes."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.trends.deps import get_organization_id, get_trend_service
from omnexa.domains.trends.schemas import (
    RadarViewResponse,
    TrendClusterAndScoreRequest,
    TrendClusterAndScoreResponse,
    TrendClusterCreateRequest,
    TrendClusterListResponse,
    TrendClusterResponse,
    TrendClusterUpdateRequest,
    TrendDrillDownResponse,
    TrendSignalBatchIngestRequest,
    TrendSignalCreateRequest,
    TrendSignalListResponse,
    TrendSignalResponse,
    TrendSignalSyncRequest,
    TrendSignalSyncResponse,
    TrendWatchlistCreateRequest,
    TrendWatchlistListResponse,
    TrendWatchlistResponse,
    TrendWatchlistUpdateRequest,
)
from omnexa.domains.trends.service import TrendService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/trends", tags=["Trend Intelligence"])


# =============================================================================
# Signals
# =============================================================================
@router.post("/signals", response_model=TrendSignalResponse, status_code=status.HTTP_201_CREATED)
async def ingest_signal(
    payload: TrendSignalCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendSignalResponse:
    """Ingest a normalized trend signal."""
    try:
        return await service.ingest_signal(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to ingest trend signal",
        ) from exc


@router.post(
    "/signals/batch",
    response_model=list[TrendSignalResponse],
    status_code=status.HTTP_201_CREATED,
)
async def batch_ingest_signals(
    payload: TrendSignalBatchIngestRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[TrendSignalResponse]:
    """Ingest multiple trend signals in batch."""
    try:
        return await service.batch_ingest_signals(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to batch ingest trend signals",
        ) from exc


@router.post("/signals/sync-gsc", response_model=TrendSignalSyncResponse)
async def sync_signals_from_gsc(
    payload: TrendSignalSyncRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendSignalSyncResponse:
    """Sync trend signals from the org's real GSC query impressions.

    Returns ``status="unavailable"`` with a reason when no GSC
    connection/data exists; never fabricates signals.
    """
    return await service.sync_signals_from_gsc(
        organization_id,
        region=payload.region,
        language=payload.language,
        limit=payload.limit,
    )


@router.get("/signals", response_model=TrendSignalListResponse)
async def list_signals(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
    cluster_id: UUID | None = Query(default=None),
    topic_key: str | None = Query(default=None),
    source: str | None = Query(default=None),
    region: str | None = Query(default=None),
    language: str | None = Query(default=None),
    time_bucket: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
) -> TrendSignalListResponse:
    """List raw ingested trend signals."""
    return await service.list_signals(
        organization_id=organization_id,
        cluster_id=cluster_id,
        topic_key=topic_key,
        source=source,
        region=region,
        language=language,
        time_bucket=time_bucket,
        page=page,
        limit=limit,
    )


# =============================================================================
# The Radar
# =============================================================================
@router.get("/radar", response_model=RadarViewResponse)
async def get_radar(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
    view_type: str = Query(default="global"),
    region: str | None = Query(default=None),
    language: str | None = Query(default=None),
    industry: str | None = Query(default=None),
    audience: str | None = Query(default=None),
    time_bucket: str | None = Query(default=None),
    min_score: float = Query(default=0.0, ge=0.0, le=100.0, alias="min_composite_score"),
    limit: int = Query(default=50, ge=1, le=100),
) -> RadarViewResponse:
    """The Global Trending Topics Radar with multi-dimension filtering."""
    return await service.get_radar_view(
        organization_id=organization_id,
        view_type=view_type,
        region=region,
        language=language,
        industry=industry,
        audience=audience,
        time_bucket=time_bucket,
        min_composite_score=min_score,
        limit=limit,
    )


# =============================================================================
# Clusters
# =============================================================================
@router.post(
    "/clusters",
    response_model=TrendClusterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_cluster(
    payload: TrendClusterCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendClusterResponse:
    """Manually register a topic cluster."""
    try:
        return await service.create_cluster(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create topic cluster",
        ) from exc


@router.get("/clusters", response_model=TrendClusterListResponse)
async def list_clusters(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
) -> TrendClusterListResponse:
    """List topic clusters for the organization."""
    return await service.list_clusters(
        organization_id=organization_id,
        status=status_filter,
        category=category,
        page=page,
        limit=limit,
    )


@router.get("/clusters/{cluster_id}", response_model=TrendClusterResponse)
async def get_cluster(
    cluster_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendClusterResponse:
    """Get topic cluster details."""
    cluster = await service.get_cluster(organization_id, cluster_id)
    if not cluster:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic cluster not found",
        )
    return cluster


@router.patch("/clusters/{cluster_id}", response_model=TrendClusterResponse)
async def update_cluster(
    cluster_id: UUID,
    payload: TrendClusterUpdateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendClusterResponse:
    """Update topic cluster aliases, category, or status."""
    cluster = await service.update_cluster(organization_id, cluster_id, payload)
    if not cluster:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic cluster not found",
        )
    return cluster


@router.delete("/clusters/{cluster_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cluster(
    cluster_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Delete a topic cluster."""
    deleted = await service.delete_cluster(organization_id, cluster_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic cluster not found",
        )


@router.get(
    "/clusters/{cluster_id}/drilldown",
    response_model=TrendDrillDownResponse,
)
async def get_cluster_drilldown(
    cluster_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendDrillDownResponse:
    """Explainability drill-down for a trend topic cluster."""
    res = await service.get_cluster_drilldown(organization_id, cluster_id)
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic cluster not found",
        )
    return res


@router.post("/cluster-and-score", response_model=TrendClusterAndScoreResponse)
async def cluster_and_score(
    payload: TrendClusterAndScoreRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendClusterAndScoreResponse:
    """Execute clustering of unassigned signals and calculate multidimensional scores."""
    return await service.cluster_and_score(organization_id, payload)


# =============================================================================
# Watchlists
# =============================================================================


@router.post(
    "/watchlist",
    response_model=TrendWatchlistResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_to_watchlist(
    payload: TrendWatchlistCreateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendWatchlistResponse:
    """Add a topic to the organization's watchlist."""
    try:
        return await service.add_to_watchlist(organization_id, payload)
    except Exception as exc:
        logger.exception("request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to add to watchlist",
        ) from exc


@router.get("/watchlist", response_model=TrendWatchlistListResponse)
async def list_watchlist(
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
    is_active: bool | None = Query(default=None),
) -> TrendWatchlistListResponse:
    """List tracked topics in the organization's watchlist."""
    return await service.list_watchlist(organization_id, is_active=is_active)


@router.patch("/watchlist/{item_id}", response_model=TrendWatchlistResponse)
async def update_watchlist_item(
    item_id: UUID,
    payload: TrendWatchlistUpdateRequest,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> TrendWatchlistResponse:
    """Update a watchlist item."""
    item = await service.update_watchlist_item(organization_id, item_id, payload)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Watchlist item not found",
        )
    return item


@router.delete("/watchlist/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_watchlist_item(
    item_id: UUID,
    organization_id: Annotated[UUID, Depends(get_organization_id)],
    service: Annotated[TrendService, Depends(get_trend_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Remove an item from the watchlist."""
    deleted = await service.delete_watchlist_item(organization_id, item_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Watchlist item not found",
        )
