"""Repository layer for Content Intelligence (Phase 23)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from omnexa.domains.content.models import (
    ContentApprovalModel,
    ContentBriefModel,
    ContentCitationModel,
    ContentDraftModel,
)


class ContentRepository:
    """Async repository for content briefs, drafts, citations, and approvals."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # =========================================================================
    # Content Briefs
    # =========================================================================

    async def create_brief(self, brief: ContentBriefModel) -> ContentBriefModel:
        self.session.add(brief)
        await self.session.flush()
        return brief

    async def get_brief_by_id(
        self, organization_id: UUID, brief_id: UUID
    ) -> ContentBriefModel | None:
        query = (
            select(ContentBriefModel)
            .where(
                ContentBriefModel.organization_id == organization_id,
                ContentBriefModel.id == brief_id,
            )
            .options(selectinload(ContentBriefModel.drafts))
        )
        res = await self.session.execute(query)
        return res.scalar_one_or_none()

    async def list_briefs(
        self,
        organization_id: UUID,
        *,
        status: str | None = None,
        topic: str | None = None,
        opportunity_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[ContentBriefModel], int]:
        filters = [ContentBriefModel.organization_id == organization_id]
        if status:
            filters.append(ContentBriefModel.status == status)
        if topic:
            filters.append(ContentBriefModel.topic.ilike(f'%{topic}%'))
        if opportunity_id:
            filters.append(ContentBriefModel.opportunity_id == opportunity_id)

        count_query = select(func.count(ContentBriefModel.id)).where(*filters)
        total_res = await self.session.execute(count_query)
        total = total_res.scalar() or 0

        data_query = (
            select(ContentBriefModel)
            .where(*filters)
            .order_by(ContentBriefModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        data_res = await self.session.execute(data_query)
        return list(data_res.scalars().all()), total

    async def delete_brief(self, organization_id: UUID, brief_id: UUID) -> bool:
        stmt = delete(ContentBriefModel).where(
            ContentBriefModel.organization_id == organization_id,
            ContentBriefModel.id == brief_id,
        )
        res = await self.session.execute(stmt)
        rowcount = getattr(res, 'rowcount', 0)
        return int(rowcount or 0) > 0

    # =========================================================================
    # Content Drafts
    # =========================================================================

    async def create_draft(self, draft: ContentDraftModel) -> ContentDraftModel:
        self.session.add(draft)
        await self.session.flush()
        return draft

    async def get_draft_by_id(
        self, organization_id: UUID, draft_id: UUID
    ) -> ContentDraftModel | None:
        query = (
            select(ContentDraftModel)
            .where(
                ContentDraftModel.organization_id == organization_id,
                ContentDraftModel.id == draft_id,
            )
            .options(
                selectinload(ContentDraftModel.citations),
                selectinload(ContentDraftModel.approvals),
                selectinload(ContentDraftModel.brief),
            )
        )
        res = await self.session.execute(query)
        return res.scalar_one_or_none()

    async def list_drafts(
        self,
        organization_id: UUID,
        *,
        brief_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[ContentDraftModel], int]:
        filters = [ContentDraftModel.organization_id == organization_id]
        if brief_id:
            filters.append(ContentDraftModel.brief_id == brief_id)
        if status:
            filters.append(ContentDraftModel.status == status)

        count_query = select(func.count(ContentDraftModel.id)).where(*filters)
        total_res = await self.session.execute(count_query)
        total = total_res.scalar() or 0

        data_query = (
            select(ContentDraftModel)
            .where(*filters)
            .options(
                selectinload(ContentDraftModel.citations),
                selectinload(ContentDraftModel.approvals),
            )
            .order_by(ContentDraftModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        data_res = await self.session.execute(data_query)
        return list(data_res.scalars().all()), total

    async def get_latest_draft_version(self, organization_id: UUID, brief_id: UUID) -> int:
        query = select(func.max(ContentDraftModel.version)).where(
            ContentDraftModel.organization_id == organization_id,
            ContentDraftModel.brief_id == brief_id,
        )
        res = await self.session.execute(query)
        max_ver = res.scalar()
        return max_ver if max_ver is not None else 0

    async def delete_draft(self, organization_id: UUID, draft_id: UUID) -> bool:
        stmt = delete(ContentDraftModel).where(
            ContentDraftModel.organization_id == organization_id,
            ContentDraftModel.id == draft_id,
        )
        res = await self.session.execute(stmt)
        rowcount = getattr(res, 'rowcount', 0)
        return int(rowcount or 0) > 0

    # =========================================================================
    # Citations
    # =========================================================================

    async def create_citation(self, citation: ContentCitationModel) -> ContentCitationModel:
        self.session.add(citation)
        await self.session.flush()
        return citation

    async def get_citation_by_id(
        self, organization_id: UUID, citation_id: UUID
    ) -> ContentCitationModel | None:
        query = select(ContentCitationModel).where(
            ContentCitationModel.organization_id == organization_id,
            ContentCitationModel.id == citation_id,
        )
        res = await self.session.execute(query)
        return res.scalar_one_or_none()

    async def list_citations_for_draft(
        self, organization_id: UUID, draft_id: UUID
    ) -> list[ContentCitationModel]:
        query = (
            select(ContentCitationModel)
            .where(
                ContentCitationModel.organization_id == organization_id,
                ContentCitationModel.draft_id == draft_id,
            )
            .order_by(ContentCitationModel.created_at.asc())
        )
        res = await self.session.execute(query)
        return list(res.scalars().all())

    # =========================================================================
    # Approvals
    # =========================================================================

    async def create_approval(self, approval: ContentApprovalModel) -> ContentApprovalModel:
        self.session.add(approval)
        await self.session.flush()
        return approval

    async def list_approvals_for_draft(
        self, organization_id: UUID, draft_id: UUID
    ) -> list[ContentApprovalModel]:
        query = (
            select(ContentApprovalModel)
            .where(
                ContentApprovalModel.organization_id == organization_id,
                ContentApprovalModel.draft_id == draft_id,
            )
            .order_by(ContentApprovalModel.created_at.desc())
        )
        res = await self.session.execute(query)
        return list(res.scalars().all())
