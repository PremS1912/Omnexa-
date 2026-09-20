"""Service layer for Content Intelligence (Phase 23)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.content.generator import ContentGenerator
from omnexa.domains.content.grounding import evaluate_text_grounding
from omnexa.domains.content.models import (
    ContentApprovalModel,
    ContentBriefModel,
    ContentCitationModel,
    ContentDraftModel,
)
from omnexa.domains.content.optimizer import optimize_content
from omnexa.domains.content.repository import ContentRepository
from omnexa.domains.content.schemas import (
    ContentApprovalCreate,
    ContentApprovalResponse,
    ContentBriefCreate,
    ContentBriefListResponse,
    ContentBriefResponse,
    ContentBriefUpdate,
    ContentCitationCreate,
    ContentCitationResponse,
    ContentDraftCreate,
    ContentDraftListResponse,
    ContentDraftResponse,
    ContentDraftUpdate,
    ContentOptimizationRequest,
    ContentOptimizationResponse,
    GenerateDraftRequest,
    GroundingEvaluationRequest,
    GroundingEvaluationResponse,
)
from omnexa.domains.opportunities.repository import OpportunityRepository


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ContentService:
    """Orchestrates content intelligence, briefs, grounded drafting, optimization, and approvals."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        repository: ContentRepository | None = None,
        opportunity_repository: OpportunityRepository | None = None,
        gateway_service: GatewayService | None = None,
        generator: ContentGenerator | None = None,
    ) -> None:
        self.session = session
        self.repository = repository or ContentRepository(session)
        self.opportunity_repository = opportunity_repository or OpportunityRepository(session)
        self.gateway_service = gateway_service
        self.generator = generator or ContentGenerator(gateway_service=gateway_service)

    # =========================================================================
    # Briefs
    # =========================================================================

    async def create_brief(
        self, organization_id: UUID, payload: ContentBriefCreate
    ) -> ContentBriefResponse:
        """Create a content brief."""
        brief = ContentBriefModel(
            organization_id=organization_id,
            opportunity_id=payload.opportunity_id,
            title=payload.title,
            topic=payload.topic,
            target_audience=payload.target_audience,
            target_intent=payload.target_intent,
            primary_keywords=payload.primary_keywords,
            secondary_keywords=payload.secondary_keywords,
            competitor_urls=payload.competitor_urls,
            outline=payload.outline,
            tone=payload.tone,
            target_word_count=payload.target_word_count,
            key_takeaways=payload.key_takeaways,
            internal_link_suggestions=payload.internal_link_suggestions,
            external_link_suggestions=payload.external_link_suggestions,
            soundness_flags=payload.soundness_flags,
            status=payload.status,
            metadata_json=payload.metadata,
        )
        created = await self.repository.create_brief(brief)
        await self.session.commit()
        return ContentBriefResponse.model_validate(created)

    async def compile_brief_from_opportunity(
        self,
        organization_id: UUID,
        opportunity_id: UUID,
        *,
        target_audience: str | None = None,
        tone: str = 'professional',
        target_word_count: int = 1500,
    ) -> ContentBriefResponse:
        """Compile a grounded brief automatically from an opportunity."""
        opp = await self.opportunity_repository.get_opportunity(organization_id, opportunity_id)
        if opp is None:
            raise ValueError(f'Opportunity {opportunity_id} not found for this organization.')

        brief_create = self.generator.compile_brief_from_opportunity(
            opp,
            target_audience=target_audience,
            tone=tone,
            target_word_count=target_word_count,
        )
        return await self.create_brief(organization_id, brief_create)

    async def get_brief(self, organization_id: UUID, brief_id: UUID) -> ContentBriefResponse | None:
        brief = await self.repository.get_brief_by_id(organization_id, brief_id)
        if brief is None:
            return None
        return ContentBriefResponse.model_validate(brief)

    async def list_briefs(
        self,
        organization_id: UUID,
        *,
        status: str | None = None,
        topic: str | None = None,
        opportunity_id: UUID | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> ContentBriefListResponse:
        offset = (page - 1) * limit
        items, total = await self.repository.list_briefs(
            organization_id,
            status=status,
            topic=topic,
            opportunity_id=opportunity_id,
            offset=offset,
            limit=limit,
        )
        pages = (total + limit - 1) // limit if total > 0 else 1
        return ContentBriefListResponse(
            items=[ContentBriefResponse.model_validate(b) for b in items],
            total=total,
            page=page,
            limit=limit,
            pages=pages,
        )

    async def update_brief(
        self, organization_id: UUID, brief_id: UUID, payload: ContentBriefUpdate
    ) -> ContentBriefResponse | None:
        brief = await self.repository.get_brief_by_id(organization_id, brief_id)
        if brief is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        if 'metadata' in update_data:
            brief.metadata_json = update_data.pop('metadata')

        for k, v in update_data.items():
            setattr(brief, k, v)

        brief.updated_at = _utcnow()
        await self.session.commit()
        return ContentBriefResponse.model_validate(brief)

    async def delete_brief(self, organization_id: UUID, brief_id: UUID) -> bool:
        deleted = await self.repository.delete_brief(organization_id, brief_id)
        await self.session.commit()
        return deleted

    # =========================================================================
    # Drafts & Generation
    # =========================================================================

    async def create_draft(
        self, organization_id: UUID, payload: ContentDraftCreate
    ) -> ContentDraftResponse:
        """Create a draft manually with citations and evaluation."""
        brief = await self.repository.get_brief_by_id(organization_id, payload.brief_id)
        if brief is None:
            raise ValueError(f'Brief {payload.brief_id} not found.')

        words = len(re.findall(r'\b\w+\b', payload.body_markdown))

        # Grounding evaluation
        evidence_dicts = [
            {
                'source_title': c.source_title,
                'source_excerpt': c.source_excerpt,
                'source_domain': c.source_domain,
                'source_id': c.source_id,
            }
            for c in payload.citations
        ]
        grounding_res = evaluate_text_grounding(payload.body_markdown, evidence_dicts)

        # Optimization evaluation
        opt_res = optimize_content(
            payload.body_markdown,
            primary_keywords=brief.primary_keywords,
            secondary_keywords=brief.secondary_keywords,
            target_intent=brief.target_intent,
            target_word_count=brief.target_word_count,
            citation_count=len(payload.citations),
        )

        draft = ContentDraftModel(
            organization_id=organization_id,
            brief_id=payload.brief_id,
            version=payload.version,
            title=payload.title,
            body_markdown=payload.body_markdown,
            summary=payload.summary,
            word_count=words,
            status=payload.status,
            grounding_score=grounding_res.grounding_score,
            grounded_status=grounding_res.grounded_status,
            optimization_score=opt_res.overall_score,
            optimization_breakdown=opt_res.breakdown,
            metadata_json=payload.metadata,
        )
        created_draft = await self.repository.create_draft(draft)

        for cit in payload.citations:
            cit_model = ContentCitationModel(
                organization_id=organization_id,
                draft_id=created_draft.id,
                source_domain=cit.source_domain,
                source_id=cit.source_id,
                source_title=cit.source_title,
                source_url=cit.source_url,
                source_excerpt=cit.source_excerpt,
                claim_text=cit.claim_text,
                anchor_location=cit.anchor_location,
                is_verified=cit.is_verified,
                confidence_score=cit.confidence_score,
            )
            await self.repository.create_citation(cit_model)

        await self.session.commit()
        full_draft = await self.repository.get_draft_by_id(organization_id, created_draft.id)
        if full_draft is None:
            raise ValueError(f'Draft {created_draft.id} could not be retrieved.')
        return ContentDraftResponse.model_validate(full_draft)

    async def generate_grounded_draft(
        self, organization_id: UUID, request: GenerateDraftRequest
    ) -> ContentDraftResponse:
        """Generate a grounded content draft via AI Gateway adhering to the brief."""
        brief = await self.repository.get_brief_by_id(organization_id, request.brief_id)
        if brief is None:
            raise ValueError(f'Brief {request.brief_id} not found.')

        evidence_sources: list[dict[str, Any]] = []
        if brief.opportunity_id:
            opp = await self.opportunity_repository.get_opportunity(
                organization_id, brief.opportunity_id
            )
            if opp:
                for ev in opp.evidences or []:
                    metrics_str = ' '.join(f'{k}: {v}' for k, v in (ev.metrics or {}).items())
                    evidence_sources.append(
                        {
                            'source_title': f'{ev.source_domain.upper()} finding: {ev.finding_type}',
                            'source_excerpt': f'{ev.finding_type} observed with metrics {metrics_str}',
                            'source_domain': ev.source_domain,
                            'source_id': ev.source_id or str(ev.id),
                            'anchor_location': 'Key Findings & Strategic Analysis',
                            'confidence_score': 1.0,
                        }
                    )

        if not evidence_sources:
            evidence_sources.append(
                {
                    'source_title': f'Topic Context: {brief.topic}',
                    'source_excerpt': f'{brief.topic} content strategy for {brief.target_audience}',
                    'source_domain': 'content_brief',
                    'source_id': str(brief.id),
                    'anchor_location': 'Introduction',
                    'confidence_score': 1.0,
                }
            )

        body_markdown, summary, citations = await self.generator.generate_grounded_draft(
            brief_title=brief.title,
            topic=brief.topic,
            target_audience=brief.target_audience,
            target_intent=brief.target_intent,
            tone=brief.tone,
            primary_keywords=brief.primary_keywords,
            secondary_keywords=brief.secondary_keywords,
            outline=brief.outline,
            key_takeaways=brief.key_takeaways,
            evidence_sources=evidence_sources,
            custom_instructions=request.custom_instructions,
            model_role=request.model_role,
            temperature=request.temperature,
            max_tokens=request.max_tokens or 4000,
        )

        latest_version = await self.repository.get_latest_draft_version(
            organization_id, request.brief_id
        )
        new_version = latest_version + 1

        draft_create = ContentDraftCreate(
            brief_id=brief.id,
            title=brief.title,
            body_markdown=body_markdown,
            summary=summary,
            version=new_version,
            status='draft',
            citations=citations if request.include_citations else [],
            metadata={'generated_via': 'ai_gateway', 'model_role': request.model_role},
        )
        return await self.create_draft(organization_id, draft_create)

    async def get_draft(self, organization_id: UUID, draft_id: UUID) -> ContentDraftResponse | None:
        draft = await self.repository.get_draft_by_id(organization_id, draft_id)
        if draft is None:
            return None
        return ContentDraftResponse.model_validate(draft)

    async def list_drafts(
        self,
        organization_id: UUID,
        *,
        brief_id: UUID | None = None,
        status: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> ContentDraftListResponse:
        offset = (page - 1) * limit
        items, total = await self.repository.list_drafts(
            organization_id,
            brief_id=brief_id,
            status=status,
            offset=offset,
            limit=limit,
        )
        pages = (total + limit - 1) // limit if total > 0 else 1
        return ContentDraftListResponse(
            items=[ContentDraftResponse.model_validate(d) for d in items],
            total=total,
            page=page,
            limit=limit,
            pages=pages,
        )

    async def update_draft(
        self, organization_id: UUID, draft_id: UUID, payload: ContentDraftUpdate
    ) -> ContentDraftResponse | None:
        draft = await self.repository.get_draft_by_id(organization_id, draft_id)
        if draft is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        if 'metadata' in update_data:
            draft.metadata_json = update_data.pop('metadata')

        for k, v in update_data.items():
            setattr(draft, k, v)

        if payload.body_markdown is not None:
            draft.word_count = len(re.findall(r'\b\w+\b', draft.body_markdown))

        draft.updated_at = _utcnow()
        await self.session.commit()
        return ContentDraftResponse.model_validate(draft)

    async def delete_draft(self, organization_id: UUID, draft_id: UUID) -> bool:
        deleted = await self.repository.delete_draft(organization_id, draft_id)
        await self.session.commit()
        return deleted

    # =========================================================================
    # Approvals
    # =========================================================================

    async def decide_draft(
        self,
        organization_id: UUID,
        draft_id: UUID,
        user_id: UUID | None,
        payload: ContentApprovalCreate,
    ) -> ContentApprovalResponse:
        """Record an explicit per-item approval, rejection, or revision decision."""
        draft = await self.repository.get_draft_by_id(organization_id, draft_id)
        if draft is None:
            raise ValueError(f'Draft {draft_id} not found.')

        if payload.decision == 'approved':
            draft.status = 'approved'
        elif payload.decision == 'rejected':
            draft.status = 'rejected'
        elif payload.decision == 'revision_requested':
            draft.status = 'in_review'

        approval = ContentApprovalModel(
            organization_id=organization_id,
            draft_id=draft_id,
            decision=payload.decision,
            decided_by=user_id,
            reason=payload.reason,
            feedback_notes=payload.feedback_notes,
            metadata_json=payload.metadata,
            decided_at=_utcnow(),
        )
        created_appr = await self.repository.create_approval(approval)
        draft.updated_at = _utcnow()
        await self.session.commit()
        return ContentApprovalResponse.model_validate(created_appr)

    # =========================================================================
    # Citations
    # =========================================================================

    async def add_citation(
        self, organization_id: UUID, draft_id: UUID, payload: ContentCitationCreate
    ) -> ContentCitationResponse:
        """Add a structural citation to a draft."""
        draft = await self.repository.get_draft_by_id(organization_id, draft_id)
        if draft is None:
            raise ValueError(f'Draft {draft_id} not found.')

        citation = ContentCitationModel(
            organization_id=organization_id,
            draft_id=draft_id,
            source_domain=payload.source_domain,
            source_id=payload.source_id,
            source_title=payload.source_title,
            source_url=payload.source_url,
            source_excerpt=payload.source_excerpt,
            claim_text=payload.claim_text,
            anchor_location=payload.anchor_location,
            is_verified=payload.is_verified,
            confidence_score=payload.confidence_score,
        )
        created = await self.repository.create_citation(citation)
        await self.session.commit()
        return ContentCitationResponse.model_validate(created)

    async def list_citations(
        self, organization_id: UUID, draft_id: UUID
    ) -> list[ContentCitationResponse]:
        citations = await self.repository.list_citations_for_draft(organization_id, draft_id)
        return [ContentCitationResponse.model_validate(c) for c in citations]

    # =========================================================================
    # Grounding & Optimization
    # =========================================================================

    async def evaluate_grounding(
        self, organization_id: UUID, request: GroundingEvaluationRequest
    ) -> GroundingEvaluationResponse:
        """Evaluate grounding of a draft or raw text against evidence."""
        text = request.text_content
        evidence = list(request.evidence_sources)

        if request.draft_id:
            draft = await self.repository.get_draft_by_id(organization_id, request.draft_id)
            if draft:
                text = draft.body_markdown
                if not evidence:
                    evidence = [
                        {
                            'source_title': c.source_title,
                            'source_excerpt': c.source_excerpt,
                            'source_domain': c.source_domain,
                            'source_id': c.source_id,
                        }
                        for c in draft.citations
                    ]

        if not text:
            raise ValueError('Either draft_id or text_content must be provided.')

        return evaluate_text_grounding(text, evidence)

    async def optimize_draft(
        self, organization_id: UUID, request: ContentOptimizationRequest
    ) -> ContentOptimizationResponse:
        """Run content optimization analysis on a draft or raw text."""
        text = request.body_markdown
        p_kws = list(request.primary_keywords)
        s_kws = list(request.secondary_keywords)
        intent = request.target_intent
        target_words = request.target_word_count
        cit_count = 0

        if request.draft_id:
            draft = await self.repository.get_draft_by_id(organization_id, request.draft_id)
            if draft:
                text = draft.body_markdown
                cit_count = len(draft.citations)
                if draft.brief:
                    p_kws = p_kws or draft.brief.primary_keywords
                    s_kws = s_kws or draft.brief.secondary_keywords
                    intent = draft.brief.target_intent or intent
                    target_words = draft.brief.target_word_count or target_words

        if not text:
            raise ValueError('Either draft_id or body_markdown must be provided.')

        return optimize_content(
            text,
            primary_keywords=p_kws,
            secondary_keywords=s_kws,
            target_intent=intent,
            target_word_count=target_words,
            citation_count=cit_count,
        )
