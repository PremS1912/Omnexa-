"""Website audit service.

Org-scoped from the first filter: an audit id belonging to another
organisation is indistinguishable from a missing one. The request
session commits on POST (see ``omnexa.db.session.get_session``), so the
service flushes but never commits.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.audit.fetcher import AuditFetcher
from omnexa.domains.audit.models import WebsiteAudit
from omnexa.domains.audit.schemas import normalize_audit_url
from omnexa.domains.audit.scoring import score_site

__all__ = ["AuditNotFound", "AuditService"]


class AuditNotFound(Exception):
    """Audit does not exist in the caller's organisation scope."""


class AuditService:
    def __init__(self, session: AsyncSession, fetcher: AuditFetcher | None = None) -> None:
        self.session = session
        self.fetcher = fetcher or AuditFetcher()

    async def create_audit(self, organization_id: UUID, url: str) -> WebsiteAudit:
        """Run an audit now and persist the report.

        Blocked URLs (SSRF guard) raise ``AuditFetchError`` with
        ``blocked=True`` and persist nothing; unreachable sites persist
        a ``failed`` report so the attempt is visible in history.
        """
        normalized = normalize_audit_url(url)
        snapshot = await self.fetcher.fetch_site(normalized)
        outcome = score_site(snapshot)
        audit = WebsiteAudit(
            organization_id=organization_id,
            url=normalized,
            final_url=snapshot.homepage.final_url if snapshot.homepage else None,
            status=outcome.status,
            overall_score=outcome.overall_score,
            scores=outcome.scores,
            findings=outcome.findings,
            top_fixes=outcome.top_fixes,
            evidence=outcome.evidence,
            pages_sampled=outcome.pages_sampled,
        )
        self.session.add(audit)
        await self.session.flush()
        await self.session.refresh(audit)
        return audit

    async def list_audits(self, organization_id: UUID, *, limit: int = 50) -> list[WebsiteAudit]:
        result = await self.session.execute(
            select(WebsiteAudit)
            .where(WebsiteAudit.organization_id == organization_id)
            .order_by(WebsiteAudit.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_audit(self, organization_id: UUID, audit_id: UUID) -> WebsiteAudit:
        result = await self.session.execute(
            select(WebsiteAudit).where(
                WebsiteAudit.id == audit_id,
                WebsiteAudit.organization_id == organization_id,
            )
        )
        audit = result.scalar_one_or_none()
        if audit is None:
            raise AuditNotFound("Website audit not found.")
        return audit
