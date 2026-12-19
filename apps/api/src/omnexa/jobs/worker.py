import asyncio
import os
import signal
import socket
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from omnexa.core.config import settings
from omnexa.core.logging import configure_logging, get_logger
from omnexa.db.session import close_db, get_session_factory
from omnexa.domains.competitor.service import CompetitorService
from omnexa.domains.content.schemas import (
    ContentOptimizationRequest,
    GenerateDraftRequest,
    GroundingEvaluationRequest,
)
from omnexa.domains.content.service import ContentService
from omnexa.domains.integrations.providers import register_proof_providers
from omnexa.domains.integrations.service import IntegrationService
from omnexa.domains.jobs.repository import JobModel, JobsRepository
from omnexa.domains.jobs.service import JobsService
from omnexa.domains.opportunities.schemas import OpportunityGenerateRequest
from omnexa.domains.opportunities.service import OpportunityService
from omnexa.domains.seo.service import SEOService
from omnexa.domains.trends.schemas import TrendClusterAndScoreRequest
from omnexa.domains.trends.service import TrendService
from omnexa.domains.workflows.service import WorkflowService

logger = get_logger(__name__)
SessionFactory = async_sessionmaker[AsyncSession]
Sleep = Callable[[float], Awaitable[None]]


class JobWorker:
    def __init__(
        self,
        session_factory: SessionFactory | None = None,
        worker_id: str | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        configured_worker_id = settings.worker_id.strip()
        self.session_factory = session_factory or get_session_factory()
        self.worker_id = (
            worker_id or configured_worker_id or f"{socket.gethostname()}-{os.getpid()}"
        )
        self.sleep = sleep

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        stop_event = stop_event or asyncio.Event()
        consecutive_failures = 0
        while not stop_event.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                consecutive_failures += 1
                logger.error(
                    "Worker iteration failed",
                    worker_id=self.worker_id,
                    error_type=type(exc).__name__,
                    code=getattr(exc, "code", "worker.iteration_failed"),
                )
                delay = min(
                    30.0,
                    settings.worker_poll_interval_seconds
                    * (2 ** min(consecutive_failures - 1, 10)),
                )
                await self.sleep(delay)
            else:
                consecutive_failures = 0
                await self.sleep(settings.worker_poll_interval_seconds)

    async def run_once(self) -> UUID | None:
        async with self.session_factory() as session:
            repository = JobsRepository(session)
            await repository.recover_stale()
            job = await repository.claim_next(
                self.worker_id,
                lease_seconds=settings.worker_lease_seconds,
            )
            if job is None:
                await session.commit()
                return None
            await session.commit()

        await self.process_job(job)
        return job.id

    async def process_job(self, job: JobModel) -> None:
        if job.organization_id is None or job.claim_token is None:
            logger.error(
                "Worker skipped job with missing claim context",
                worker_id=self.worker_id,
                job_id=str(job.id),
            )
            return

        cancel_event = asyncio.Event()
        requeue_event = asyncio.Event()
        monitor = asyncio.create_task(
            self._monitor_claim(job.id, job.claim_token, cancel_event, requeue_event),
        )
        try:
            async with self.session_factory() as session:
                result = await self._execute(session, job, cancel_event)
                await session.commit()
            await self._complete(job.id, job.claim_token, result)
        except asyncio.CancelledError:
            if requeue_event.is_set():
                await self._requeue_claimed(job.id, job.claim_token)
            else:
                await self._cancel_claimed(job.id, job.claim_token)
        except Exception as exc:
            await self._fail(job.id, job.claim_token, exc)
        finally:
            monitor.cancel()
            await self._wait_for_monitor(monitor)

    async def _execute(
        self,
        session: Any,
        job: JobModel,
        cancel_event: asyncio.Event,
    ) -> dict[str, Any]:
        if job.organization_id is None:
            raise ValueError("Job organization is missing")
        payload = job.payload or {}
        if job.type == "integration.action":
            if hasattr(session, "execute") and callable(session.execute):
                res = await session.execute(
                    job.organization_id,
                    _required_uuid(payload, "connection_id"),
                    _required_string(payload, "action_key"),
                    _required_dict(payload, "arguments"),
                    approval_id=_optional_uuid(payload.get("approval_id")),
                    actor_user_id=_optional_uuid(payload.get("actor_user_id")),
                    idempotency_key=_optional_string(payload.get("idempotency_key")),
                    cancel_event=cancel_event,
                )
                return dict(res) if isinstance(res, dict) else {}
            service = IntegrationService(session)
            return await service.execute(
                job.organization_id,
                _required_uuid(payload, "connection_id"),
                _required_string(payload, "action_key"),
                _required_dict(payload, "arguments"),
                approval_id=_optional_uuid(payload.get("approval_id")),
                actor_user_id=_optional_uuid(payload.get("actor_user_id")),
                idempotency_key=_optional_string(payload.get("idempotency_key")),
                cancel_event=cancel_event,
            )
        if job.type == "integration.webhook":
            if hasattr(session, "process_webhook_event") and callable(
                session.process_webhook_event
            ):
                res = await session.process_webhook_event(
                    job.organization_id,
                    _required_string(payload, "event_id"),
                )
                return dict(res) if isinstance(res, dict) else {}
            service = IntegrationService(session)
            return await service.process_webhook_event(
                job.organization_id,
                _required_string(payload, "event_id"),
            )
        if job.type == "seo.crawl":
            seo_service: SEOService = (
                session if isinstance(session, SEOService) else SEOService(session)
            )
            crawl = await seo_service.run_crawl(
                job.organization_id,
                _required_uuid(payload, "crawl_id"),
                cancel_event=cancel_event,
            )
            return {
                "crawl_id": str(crawl.id),
                "status": crawl.status,
                "seo_score": crawl.seo_score,
                "total_urls_crawled": crawl.total_urls_crawled,
                "total_issues_count": crawl.total_issues_count,
            }
        if job.type == "seo.gsc_sync":
            seo_service = session if isinstance(session, SEOService) else SEOService(session)
            synced_count = await seo_service.sync_gsc(
                job.organization_id,
                _required_uuid(payload, "site_id"),
                days=int(payload.get("days", 28)),
                cancel_event=cancel_event,
            )
            return {
                "site_id": str(payload.get("site_id")),
                "source": "google_search_console",
                "observations_synced": synced_count,
            }
        if job.type == "seo.ga_sync":
            seo_service = session if isinstance(session, SEOService) else SEOService(session)
            synced_count = await seo_service.sync_ga(
                job.organization_id,
                _required_uuid(payload, "site_id"),
                days=int(payload.get("days", 28)),
                cancel_event=cancel_event,
            )
            return {
                "site_id": str(payload.get("site_id")),
                "source": "google_analytics",
                "observations_synced": synced_count,
            }
        if job.type == "competitor.analyze_gap":
            competitor_service = (
                session if isinstance(session, CompetitorService) else CompetitorService(session)
            )
            gap_analysis = await competitor_service.analyze_keyword_gaps(job.organization_id)
            signals = await competitor_service.detect_market_signals(job.organization_id)
            return {
                "total_keywords_analyzed": gap_analysis.summary.total_keywords_analyzed,
                "missing_count": gap_analysis.summary.missing_count,
                "weak_count": gap_analysis.summary.weak_count,
                "signals_detected": len(signals),
            }
        if job.type == "competitor.sync_metrics":
            competitor_service = (
                session if isinstance(session, CompetitorService) else CompetitorService(session)
            )
            signals = await competitor_service.detect_market_signals(job.organization_id)
            return {
                "signals_detected": len(signals),
            }
        if job.type in ("trend.cluster_and_score", "trend.sync_signals"):
            trend_service = session if isinstance(session, TrendService) else TrendService(session)
            sync_result: dict[str, Any] = {}
            if job.type == "trend.sync_signals":
                # Real source sync (GSC impressions); unavailable is an
                # honest outcome recorded in the job result, not faked.
                sync = await trend_service.sync_signals_from_gsc(
                    job.organization_id,
                    region=str(payload.get("region") or "GLOBAL"),
                    language=str(payload.get("language") or "en"),
                )
                sync_result = {
                    "sync_status": sync.status,
                    "sync_created_count": sync.created_count,
                    "sync_reason": sync.reason,
                }
            req = TrendClusterAndScoreRequest(
                time_bucket=payload.get("time_bucket"),
                region=payload.get("region"),
                language=payload.get("language"),
            )
            res = await trend_service.cluster_and_score(job.organization_id, req)
            return {
                **sync_result,
                "clusters_processed": res.clusters_processed,
                "scores_calculated": res.scores_calculated,
                "signals_clustered": res.signals_clustered,
                "time_bucket": res.time_bucket,
            }
        if job.type == "opportunity.generate_and_score":
            opp_service = (
                session if isinstance(session, OpportunityService) else OpportunityService(session)
            )
            gen_req = OpportunityGenerateRequest(
                lookback_days=int(payload.get("lookback_days", 30)),
                kinds=payload.get("kinds"),
                min_confidence=float(payload.get("min_confidence", 0.0)),
                scoring_version=payload.get("scoring_version", "v1.0.0"),
            )
            gen_res = await opp_service.generate_opportunities(job.organization_id, gen_req)
            return {
                "total_generated": gen_res.total_generated,
                "created_count": gen_res.created_count,
                "updated_count": gen_res.updated_count,
                "discarded_no_evidence_count": gen_res.discarded_no_evidence_count,
                "scoring_version": gen_res.scoring_version,
            }
        if job.type == "opportunity.compile_daily_brief":
            opp_service = (
                session if isinstance(session, OpportunityService) else OpportunityService(session)
            )
            brief = await opp_service.get_or_compile_daily_brief(
                organization_id=job.organization_id,
                brief_date=payload.get("brief_date"),
                limit=int(payload.get("limit", 5)),
                force_refresh=bool(payload.get("force_refresh", False)),
            )
            return {
                "brief_id": str(brief.id),
                "brief_date": brief.brief_date,
                "total_evaluated": brief.total_candidates_evaluated,
                "suppressed_count": brief.suppressed_count,
                "items_count": len(brief.items),
            }
        if job.type == "opportunity.decay_and_expire":
            opp_service = (
                session if isinstance(session, OpportunityService) else OpportunityService(session)
            )
            decay_res = await opp_service.decay_and_expire(
                organization_id=job.organization_id,
                decay_factor=float(payload.get("decay_factor", 0.95)),
                staleness_threshold_days=int(payload.get("staleness_threshold_days", 30)),
            )
            return {
                "evaluated_count": decay_res.evaluated_count,
                "decayed_count": decay_res.decayed_count,
                "expired_count": decay_res.expired_count,
            }
        if job.type == "content.generate_brief":
            content_service = (
                session if isinstance(session, ContentService) else ContentService(session)
            )
            opp_id_raw = payload.get("opportunity_id")
            if not opp_id_raw:
                raise ValueError("opportunity_id is required for content.generate_brief")
            opp_id = UUID(str(opp_id_raw))
            content_brief = await content_service.compile_brief_from_opportunity(
                organization_id=job.organization_id,
                opportunity_id=opp_id,
                target_audience=payload.get("target_audience"),
                tone=payload.get("tone", "professional"),
                target_word_count=int(payload.get("target_word_count", 1500)),
            )
            return {
                "brief_id": str(content_brief.id),
                "title": content_brief.title,
                "topic": content_brief.topic,
                "target_intent": content_brief.target_intent,
                "target_word_count": content_brief.target_word_count,
            }
        if job.type == "content.generate_draft":
            content_service = (
                session if isinstance(session, ContentService) else ContentService(session)
            )
            brief_id_raw = payload.get("brief_id")
            if not brief_id_raw:
                raise ValueError("brief_id is required for content.generate_draft")
            gen_draft_req = GenerateDraftRequest(
                brief_id=UUID(str(brief_id_raw)),
                custom_instructions=payload.get("custom_instructions"),
                model_role=payload.get("model_role", "reasoning"),
                temperature=float(payload.get("temperature", 0.7)),
                max_tokens=int(payload.get("max_tokens", 4000)),
                include_citations=bool(payload.get("include_citations", True)),
            )
            draft = await content_service.generate_grounded_draft(
                job.organization_id, gen_draft_req
            )
            return {
                "draft_id": str(draft.id),
                "brief_id": str(draft.brief_id),
                "version": draft.version,
                "word_count": draft.word_count,
                "grounding_score": draft.grounding_score,
                "grounded_status": draft.grounded_status,
                "optimization_score": draft.optimization_score,
                "citations_count": len(draft.citations),
            }
        if job.type == "content.evaluate_grounding":
            content_service = (
                session if isinstance(session, ContentService) else ContentService(session)
            )
            ground_req = GroundingEvaluationRequest(
                draft_id=UUID(str(payload["draft_id"])) if payload.get("draft_id") else None,
                text_content=payload.get("text_content"),
                evidence_sources=payload.get("evidence_sources", []),
            )
            ground_res = await content_service.evaluate_grounding(job.organization_id, ground_req)
            return {
                "grounding_score": ground_res.grounding_score,
                "grounded_status": ground_res.grounded_status,
                "total_claims_evaluated": ground_res.total_claims_evaluated,
                "grounded_claims_count": ground_res.grounded_claims_count,
                "ungrounded_claims_count": ground_res.ungrounded_claims_count,
                "soundness_flags": ground_res.soundness_flags,
            }
        if job.type == "content.optimize":
            content_service = (
                session if isinstance(session, ContentService) else ContentService(session)
            )
            opt_req = ContentOptimizationRequest(
                draft_id=UUID(str(payload["draft_id"])) if payload.get("draft_id") else None,
                body_markdown=payload.get("body_markdown"),
                primary_keywords=payload.get("primary_keywords", []),
                secondary_keywords=payload.get("secondary_keywords", []),
                target_intent=payload.get("target_intent", "informational"),
                target_word_count=int(payload.get("target_word_count", 1500)),
            )
            opt_res = await content_service.optimize_draft(job.organization_id, opt_req)
            return {
                "overall_score": opt_res.overall_score,
                "readability_score": opt_res.readability_score,
                "keyword_score": opt_res.keyword_score,
                "structure_score": opt_res.structure_score,
                "intent_score": opt_res.intent_score,
                "citation_score": opt_res.citation_score,
                "recommendations_count": len(opt_res.recommendations),
            }
        if job.type == "workflow.execute_run":
            wf_service = (
                session if isinstance(session, WorkflowService) else WorkflowService(session)
            )
            run_id_raw = payload.get("run_id")
            if not run_id_raw:
                raise ValueError("run_id is required for workflow.execute_run")
            run_read = await wf_service.execute_run(job.organization_id, UUID(str(run_id_raw)))
            return {
                "run_id": str(run_read.id),
                "workflow_id": str(run_read.workflow_id),
                "status": run_read.status,
                "current_step_id": run_read.current_step_id,
            }
        if job.type == "workflow.resume_run":
            wf_service = (
                session if isinstance(session, WorkflowService) else WorkflowService(session)
            )
            run_id_raw = payload.get("run_id")
            if not run_id_raw:
                raise ValueError("run_id is required for workflow.resume_run")
            run_read = await wf_service.execute_run(job.organization_id, UUID(str(run_id_raw)))
            return {
                "run_id": str(run_read.id),
                "workflow_id": str(run_read.workflow_id),
                "status": run_read.status,
                "current_step_id": run_read.current_step_id,
            }
        if job.type == "workflow.evaluate_schedules":
            wf_service = (
                session if isinstance(session, WorkflowService) else WorkflowService(session)
            )
            triggered = await wf_service.evaluate_schedules(job.organization_id, sync=True)
            return {"triggered_count": len(triggered), "runs": [str(r.id) for r in triggered]}
        if job.type == "workflow.handle_event":
            wf_service = (
                session if isinstance(session, WorkflowService) else WorkflowService(session)
            )
            event_name = _required_string(payload, "event_name")
            event_payload = payload.get("payload", {})
            triggered = await wf_service.handle_event_trigger(
                job.organization_id, event_name, event_payload, sync=True
            )
            return {"triggered_count": len(triggered), "runs": [str(r.id) for r in triggered]}
        raise ValueError("Unsupported job type")

    async def _complete(self, job_id: UUID, claim_token: str, result: dict[str, Any]) -> None:
        async with self.session_factory() as session:
            service = JobsService(session)
            updated = await service.complete_job(job_id, claim_token, result)
            if updated is None:
                logger.warning(
                    "Worker could not complete job because its claim changed",
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                )
                await service.requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _fail(self, job_id: UUID, claim_token: str, exc: Exception) -> None:
        async with self.session_factory() as session:
            service = JobsService(session)
            updated = await service.fail_job(job_id, claim_token, _safe_error(exc))
            if updated is None:
                logger.warning(
                    "Worker could not fail job because its claim changed",
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                )
                await service.requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _requeue_claimed(self, job_id: UUID, claim_token: str) -> None:
        async with self.session_factory() as session:
            await JobsService(session).requeue_claimed_job(job_id, claim_token)
            await session.commit()

    async def _cancel_claimed(self, job_id: UUID, claim_token: str) -> None:
        async with self.session_factory() as session:
            await JobsService(session).cancel_claimed_job(job_id, claim_token)
            await session.commit()

    async def _monitor_claim(
        self,
        job_id: UUID,
        claim_token: str,
        cancel_event: asyncio.Event,
        requeue_event: asyncio.Event,
    ) -> None:
        interval = min(
            settings.worker_poll_interval_seconds,
            max(0.1, settings.worker_lease_seconds / 3),
        )
        consecutive_failures = 0
        while not cancel_event.is_set():
            try:
                async with self.session_factory() as session:
                    renewed = await JobsService(session).renew_lease(job_id, claim_token)
                    await session.commit()
                    if not renewed:
                        requeue_event.set()
                        cancel_event.set()
                        return
                    consecutive_failures = 0
                await self.sleep(interval)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                consecutive_failures += 1
                logger.error(
                    "Worker lease monitor failed",
                    worker_id=self.worker_id,
                    job_id=str(job_id),
                    error_type=type(exc).__name__,
                )
                if consecutive_failures >= 3:
                    requeue_event.set()
                    cancel_event.set()
                    return
                await self.sleep(interval)

    @staticmethod
    async def _wait_for_monitor(monitor: asyncio.Task[None]) -> None:
        try:
            await monitor
        except asyncio.CancelledError:
            pass


async def run_worker() -> None:
    configure_logging()
    register_proof_providers()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop_event.set)
        except (NotImplementedError, RuntimeError, ValueError):
            signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop_event.set))

    worker = JobWorker()
    try:
        await worker.run_forever(stop_event)
    finally:
        await close_db()


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Job payload {key} is invalid")
    return value


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Job payload contains an invalid string")
    return value


def _required_dict(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"Job payload {key} is invalid")
    return value


def _required_uuid(payload: dict[str, Any], key: str) -> UUID:
    return _parse_uuid(payload.get(key), key)


def _optional_uuid(value: Any) -> UUID | None:
    if value is None:
        return None
    return _parse_uuid(value, "uuid")


def _parse_uuid(value: Any, key: str) -> UUID:
    if not isinstance(value, (str, UUID)):
        raise ValueError(f"Job payload {key} is invalid")
    try:
        return value if isinstance(value, UUID) else UUID(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Job payload {key} is invalid") from exc


def _safe_error(exc: Exception) -> dict[str, str]:
    code = getattr(exc, "code", None)
    if not isinstance(code, str) or not code:
        code = "job.execution_failed"
    return {"code": code, "message": "Job execution failed"}


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
