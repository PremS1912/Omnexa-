"""Mock purge: no fabricated data on production paths.

Unknown metrics stay None/unavailable, unimplemented tools fail
honestly, template content never substitutes in production, trend
signals come from real GSC observations, and harvest failures are
reported instead of silently looking like "no findings".
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization
from omnexa.domains.competitor.models import (
    CompetitorKeywordRankingModel,
    CompetitorModel,
)
from omnexa.domains.competitor.service import CompetitorService
from omnexa.domains.seo.models import SEOMetricObservationModel


async def _org(session: AsyncSession) -> uuid.UUID:
    org = Organization(name="purge", slug=f"purge-{uuid.uuid4().hex[:12]}")
    session.add(org)
    await session.flush()
    return org.id


def _obs(org_id: uuid.UUID, metric: str, value: float, query: str = "growth software"):
    return SEOMetricObservationModel(
        organization_id=org_id,
        entity_type="query",
        entity_id=query,
        metric=metric,
        value=value,
        time_bucket="2026-12-14",
        source="google_search_console",
        confidence=1.0,
        dimensions={"query": query},
        provenance={},
    )


class TestCompetitorUnknownMetrics:
    @pytest.mark.asyncio
    async def test_org_only_keyword_unknown_volume_and_difficulty(self, session: AsyncSession):
        org_id = await _org(session)
        session.add(_obs(org_id, "position", 8.0))
        await session.flush()
        result = await CompetitorService(session).analyze_keyword_gaps(org_id)
        gap = next(g for g in result.gaps if g.keyword == "growth software")
        # Previously fabricated as volume=100, difficulty=30.
        assert gap.search_volume is None
        assert gap.difficulty is None
        assert gap.volume_source is None
        assert gap.opportunity_score is None

    @pytest.mark.asyncio
    async def test_org_keyword_volume_from_real_gsc_impressions(self, session: AsyncSession):
        org_id = await _org(session)
        session.add_all([_obs(org_id, "position", 8.0), _obs(org_id, "impressions", 1234.0)])
        await session.flush()
        result = await CompetitorService(session).analyze_keyword_gaps(org_id)
        gap = next(g for g in result.gaps if g.keyword == "growth software")
        assert gap.search_volume == 1234
        assert gap.volume_source == "gsc_impressions"
        assert gap.difficulty is None  # still unknown, not invented

    @pytest.mark.asyncio
    async def test_content_gap_never_guesses_url(self, session: AsyncSession):
        org_id = await _org(session)
        comp = CompetitorModel(organization_id=org_id, domain="rival.example", name="Rival")
        session.add(comp)
        await session.flush()
        session.add(
            CompetitorKeywordRankingModel(
                organization_id=org_id,
                competitor_id=comp.id,
                keyword="growth software",
                position=2.0,
                search_volume=900,
                difficulty=40.0,
                url=None,
                time_bucket="2026-W50",
                source="manual",
                confidence=1.0,
            )
        )
        await session.flush()
        result = await CompetitorService(session).analyze_content_gaps(org_id, comp.id)
        assert result.content_gaps
        assert result.content_gaps[0].competitor_sample_urls == []
        assert result.content_gaps[0].estimated_search_potential == 900


class TestToolsHonestFailure:
    @pytest.mark.asyncio
    async def test_db_query_read_not_implemented_not_empty_success(self, session: AsyncSession):
        from omnexa.domains.tools.exceptions import ToolNotImplemented
        from omnexa.domains.tools.service import ToolsService

        service = ToolsService.__new__(ToolsService)
        with pytest.raises(ToolNotImplemented):
            await service._execute_db_read({"query": "select 1"})


class TestContentTemplateGate:
    @pytest.mark.asyncio
    async def test_production_empty_provider_reply_raises(self, monkeypatch: pytest.MonkeyPatch):
        from omnexa.core.config import settings
        from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
        from omnexa.domains.ai_gateway.protocol import (
            BaseProviderAdapter,
            ChatCompletionRequest,
            ChatCompletionResponse,
        )
        from omnexa.domains.ai_gateway.service import GatewayService
        from omnexa.domains.content.generator import ContentGenerator

        class EmptyAdapter(BaseProviderAdapter):
            provider_name = "empty"

            async def chat(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
                return ChatCompletionResponse(content="", model=request.model)

            async def embed(self, texts: list[str], model: str = "") -> list[list[float]]:
                return [[0.0] * 8 for _ in texts]

        gateway = GatewayService(default_provider="empty", default_model="m")
        gateway.register(EmptyAdapter())
        monkeypatch.setattr(settings, "app_env", "production")
        generator = ContentGenerator(gateway_service=gateway)
        with pytest.raises(ProviderNotConfigured):
            await generator.generate_grounded_draft(
                brief_title="T",
                topic="topic",
                target_audience="readers",
                target_intent="informational",
                tone="professional",
                primary_keywords=["topic"],
                secondary_keywords=[],
                outline=[],
                key_takeaways=[],
                evidence_sources=[],
            )


class TestTrendGscSync:
    @pytest.mark.asyncio
    async def test_unavailable_without_gsc_connection(self, session: AsyncSession):
        from omnexa.domains.trends.service import TrendService

        org_id = await _org(session)
        result = await TrendService(session).sync_signals_from_gsc(org_id)
        assert result.status == "unavailable"
        assert result.created_count == 0
        assert result.reason and "Search Console" in result.reason

    @pytest.mark.asyncio
    async def test_syncs_real_impressions_idempotently(self, session: AsyncSession):
        from omnexa.domains.integrations.models import (
            IntegrationConnection,
            IntegrationDefinition,
        )
        from omnexa.domains.seo.models import SEOSiteConnectionModel
        from omnexa.domains.trends.models import TrendSignalModel
        from omnexa.domains.trends.service import TrendService

        org_id = await _org(session)
        idef = (
            await session.execute(
                select(IntegrationDefinition).where(
                    IntegrationDefinition.key == "google_search_console"
                )
            )
        ).scalar_one_or_none()
        if idef is None:
            idef = IntegrationDefinition(
                key="google_search_console",
                display_name="GSC",
                authentication_type="oauth2",
                scopes=[],
                capabilities={},
                rate_limits={},
                webhook_support=False,
                documentation_url="https://example.com",
            )
            session.add(idef)
            await session.flush()
        conn = IntegrationConnection(
            organization_id=org_id,
            definition_id=idef.id,
            name="gsc",
            status="active",
            encrypted_credentials={"ciphertext": "x", "nonce": "y"},
            credential_key_version="v1",
        )
        session.add(conn)
        await session.flush()
        session.add(
            SEOSiteConnectionModel(
                organization_id=org_id,
                site_url="https://mysite.example",
                display_name="My Site",
                gsc_connection_id=conn.id,
            )
        )
        session.add_all(
            [
                _obs(org_id, "impressions", 100.0),
                _obs(org_id, "impressions", 50.0),
            ]
        )
        await session.flush()

        service = TrendService(session)
        first = await service.sync_signals_from_gsc(org_id)
        assert first.status == "completed"
        assert first.created_count == 1
        assert first.observations_seen == 2
        signals = (
            (
                await session.execute(
                    select(TrendSignalModel).where(TrendSignalModel.organization_id == org_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(signals) == 1
        assert signals[0].source == "google_search_console"
        assert signals[0].raw_volume == 150.0

        second = await service.sync_signals_from_gsc(org_id)
        assert second.created_count == 0
        assert second.skipped_existing_count == 1


class TestHarvestErrorsSurfaced:
    @pytest.mark.asyncio
    async def test_failed_source_reported_not_silent(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ):
        from omnexa.domains.opportunities.harvester import FindingHarvester

        org_id = await _org(session)
        harvester = FindingHarvester(session)

        async def boom(*args: object, **kwargs: object) -> None:
            raise RuntimeError("trends exploded")

        monkeypatch.setattr(harvester, "_harvest_trends", boom)
        candidates = await harvester.harvest_all(org_id, 30)
        assert candidates == {}
        assert any("trends" in e and "exploded" in e for e in harvester.errors)


class TestConvergedHonestSummary:
    @pytest.mark.asyncio
    async def test_empty_org_summary_claims_no_domains(self, session: AsyncSession):
        from omnexa.domains.converged.schemas import ConvergedIntelligenceRunRequest
        from omnexa.domains.converged.service import ConvergedIntelligenceService

        org_id = await _org(session)
        result = await ConvergedIntelligenceService(session).execute_converged_loop(
            org_id, ConvergedIntelligenceRunRequest()
        )
        assert result.recommendations_generated == 0
        assert "no source domains" in (result.summary or "")
