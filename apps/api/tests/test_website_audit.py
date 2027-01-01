"""Website audit tests.

No network and no database: fetching runs against ``httpx.MockTransport``
through the real SSRF-guarded crawler client, persistence against a
minimal in-memory session double that honours the service's actual
``select`` filters (so org isolation is exercised, not assumed), and
the route contract against a locally mounted router (the coordinator
wires ``prefix="/audits"`` into the main router).
"""

from __future__ import annotations

import socket
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request
from sqlalchemy.sql import visitors
from sqlalchemy.sql.elements import BinaryExpression

from omnexa.api.v1.routes import audits as audits_route
from omnexa.domains.audit.fetcher import AuditFetcher, AuditFetchError
from omnexa.domains.audit.models import WebsiteAudit
from omnexa.domains.audit.schemas import AuditCreateRequest
from omnexa.domains.audit.scoring import score_site
from omnexa.domains.audit.service import AuditNotFound, AuditService
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.files.deps import get_organization_id

_PARAGRAPH = (
    "Acme Plumbing fixes leaks, installs bathrooms and maintains water "
    "heaters for homes and offices across the city, with same day visits, "
    "transparent pricing, licensed technicians and a written warranty on "
    "every job we complete for our customers. "
)

GOOD_HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Acme Plumbing Services in Chennai</title>
<meta name="description" content="Acme Plumbing offers same-day leak repair, bathroom installation and water heater service across Chennai with licensed technicians.">
<link rel="canonical" href="https://example.com/">
<link rel="icon" href="/favicon.ico">
<meta property="og:title" content="Acme Plumbing Services">
<meta property="og:description" content="Same-day plumbing in Chennai.">
<meta property="og:image" content="https://example.com/og.jpg">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"LocalBusiness","name":"Acme Plumbing"}}</script>
</head>
<body>
<nav>
<a href="/services">Services</a>
<a href="/about">About us</a>
<a href="/contact">Contact</a>
<a href="/privacy">Privacy policy</a>
<a href="/blog">Blog</a>
<a href="https://partner.example.org/">Partner</a>
</nav>
<h1>Plumbing services you can trust</h1>
<h2>What we do</h2>
<p>{_PARAGRAPH * 6}</p>
<h2>Why choose us</h2>
<p>{_PARAGRAPH * 4}</p>
<img src="/team.jpg" alt="Acme Plumbing team at work">
<img src="/van.jpg" alt="Acme Plumbing service van">
<p>Email us at hello@example.com for a quote.</p>
</body>
</html>"""

POOR_HTML = """<html><head></head><body>
<p>Welcome to our website.</p>
<img src="/a.jpg"><img src="/b.jpg">
</body></html>"""


def _page_html(title: str) -> str:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>{title}</title>
<meta name="description" content="A sampled page of the Acme Plumbing website with enough description text for search results.">
</head><body><h1>{title}</h1><p>{_PARAGRAPH}</p></body></html>"""


def _html_response(body: str, **headers: str) -> httpx.Response:
    return httpx.Response(
        200,
        text=body,
        headers={"content-type": "text/html; charset=utf-8", **headers},
    )


def _good_site_transport(requested: list[str] | None = None) -> httpx.MockTransport:
    sitemap_urls = (
        ["https://example.com/"]
        + [f"https://example.com/page-{i}" for i in range(1, 15)]
        + ["https://other.example.net/foreign"]
    )
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in sitemap_urls)
        + "</urlset>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if requested is not None:
            requested.append(str(request.url))
        path = request.url.path
        if path == "/":
            # Real gzip bytes: httpx decodes by Content-Encoding, and
            # the header remains visible as a performance signal.
            import gzip

            return httpx.Response(
                200,
                content=gzip.compress(GOOD_HTML.encode()),
                headers={
                    "content-type": "text/html; charset=utf-8",
                    "content-encoding": "gzip",
                    "cache-control": "public, max-age=3600",
                },
            )
        if path == "/robots.txt":
            return httpx.Response(
                200,
                text="User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n",
                headers={"content-type": "text/plain"},
            )
        if path == "/sitemap.xml":
            return httpx.Response(200, text=sitemap, headers={"content-type": "application/xml"})
        if path.startswith("/page-"):
            return _html_response(_page_html(f"Acme page {path}"))
        return httpx.Response(404, text="not found", headers={"content-type": "text/plain"})

    return httpx.MockTransport(handler)


def _poor_site_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _html_response(POOR_HTML)
        return httpx.Response(404, text="not found", headers={"content-type": "text/plain"})

    return httpx.MockTransport(handler)


class FakeSession:
    """In-memory session double honouring the service's select filters."""

    def __init__(self) -> None:
        self.rows: list[WebsiteAudit] = []
        self._pending: list[WebsiteAudit] = []

    def add(self, row: WebsiteAudit) -> None:
        self._pending.append(row)

    async def flush(self) -> None:
        for row in self._pending:
            if row.id is None:
                from omnexa.core.uuid7 import uuid7

                row.id = uuid7()
            if row.created_at is None:
                row.created_at = datetime.now(UTC) + timedelta(seconds=len(self.rows))
            self.rows.append(row)
        self._pending = []

    async def refresh(self, row: WebsiteAudit) -> None:
        return None

    async def execute(self, stmt):  # noqa: ANN001 - test double
        filters: dict[str, object] = {}
        for element in visitors.iterate(stmt.whereclause):
            if isinstance(element, BinaryExpression) and hasattr(element.left, "key"):
                filters[element.left.key] = element.right.value
        rows = [
            row
            for row in self.rows
            if all(getattr(row, key) == value for key, value in filters.items())
        ]
        rows.sort(key=lambda r: r.created_at, reverse=True)
        limit_clause = getattr(stmt, "_limit_clause", None)
        if limit_clause is not None and getattr(limit_clause, "value", None):
            rows = rows[: limit_clause.value]

        class _Result:
            def __init__(self, items: list[WebsiteAudit]) -> None:
                self._items = items

            def scalars(self):  # noqa: ANN202
                items = self._items

                class _Scalars:
                    def all(self) -> list[WebsiteAudit]:
                        return list(items)

                return _Scalars()

            def scalar_one_or_none(self) -> WebsiteAudit | None:
                return self._items[0] if self._items else None

        return _Result(rows)


# ---------------------------------------------------------------------------
# Scoring: good vs poor site
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_good_site_scores_high_and_samples_sitemap() -> None:
    requested: list[str] = []
    fetcher = AuditFetcher(transport=_good_site_transport(requested))
    snapshot = await fetcher.fetch_site("example.com")  # bare domain -> https
    outcome = score_site(snapshot)

    assert outcome.status == "completed"
    assert outcome.overall_score >= 8.0
    assert set(outcome.scores) == {"content", "ux", "seo", "trust", "performance"}
    assert all(0.0 <= score <= 10.0 for score in outcome.scores.values())
    # Homepage + capped sample of 10 same-host sitemap pages; the
    # foreign-host sitemap URL is never fetched.
    assert outcome.pages_sampled == 11
    assert not any("other.example.net" in url for url in requested)
    assert outcome.evidence["robots_txt_found"] is True
    assert outcome.evidence["sitemap_found"] is True
    assert outcome.evidence["email"] == "hello@example.com"
    assert len(outcome.top_fixes) <= 5
    for finding in outcome.findings:
        assert set(finding) == {"category", "severity", "title", "evidence", "fix"}
        assert finding["severity"] in {"critical", "high", "medium", "low"}


@pytest.mark.asyncio
async def test_poor_site_scores_low_with_evidence_findings() -> None:
    fetcher = AuditFetcher(transport=_poor_site_transport())
    snapshot = await fetcher.fetch_site("http://poor.example/")
    outcome = score_site(snapshot)

    assert outcome.status == "completed"
    assert outcome.overall_score < 4.0
    assert outcome.pages_sampled == 1
    titles = {f["title"] for f in outcome.findings}
    assert "Site is not served over HTTPS" in titles
    assert "Missing title tag" in titles
    assert "Not mobile-friendly (no viewport meta)" in titles
    assert "No contact page or link" in titles
    assert "No robots.txt" in titles
    assert "No sitemap.xml" in titles
    https_finding = next(f for f in outcome.findings if "HTTPS" in f["title"])
    assert https_finding["severity"] == "critical"
    assert outcome.findings[0]["severity"] == "critical"  # sorted worst first
    assert outcome.top_fixes  # actionable fixes, worst first
    assert outcome.top_fixes[0] == outcome.findings[0]["fix"]


@pytest.mark.asyncio
async def test_sitemap_index_child_expansion() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return _html_response(GOOD_HTML)
        if path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\n", headers={"content-type": "text/plain"}
            )
        if path == "/sitemap.xml":
            return httpx.Response(
                200,
                text=(
                    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<sitemap><loc>https://example.com/sitemap-pages.xml</loc></sitemap>"
                    "<sitemap><loc>https://other.example.net/sitemap.xml</loc></sitemap>"
                    "</sitemapindex>"
                ),
                headers={"content-type": "application/xml"},
            )
        if path == "/sitemap-pages.xml":
            return httpx.Response(
                200,
                text=(
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<url><loc>https://example.com/about</loc></url>"
                    "<url><loc>https://example.com/contact</loc></url>"
                    "</urlset>"
                ),
                headers={"content-type": "application/xml"},
            )
        return _html_response(_page_html(f"Acme {path}"))

    snapshot = await AuditFetcher(transport=httpx.MockTransport(handler)).fetch_site(
        "https://example.com/"
    )
    assert [page.final_url for page in snapshot.sampled] == [
        "https://example.com/about",
        "https://example.com/contact",
    ]


# ---------------------------------------------------------------------------
# SSRF guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://10.0.0.5/",
        "http://192.168.1.1/router",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://localhost:8000/",
        "https://example.com:22/",
        "http://user:pass@example.com/",
    ],
)
async def test_ssrf_literal_and_scheme_blocks(url: str) -> None:
    fetcher = AuditFetcher(transport=_good_site_transport())
    with pytest.raises(AuditFetchError) as excinfo:
        await fetcher.fetch_site(url)
    assert excinfo.value.blocked is True


@pytest.mark.asyncio
async def test_ssrf_redirect_to_private_ip_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://10.0.0.5/admin"})

    fetcher = AuditFetcher(transport=httpx.MockTransport(handler))
    with pytest.raises(AuditFetchError) as excinfo:
        await fetcher.fetch_site("https://example.com/")
    assert excinfo.value.blocked is True


@pytest.mark.asyncio
async def test_ssrf_hostname_resolving_to_private_ip_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_getaddrinfo(host: str, port: int, **kwargs: object) -> list[tuple]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    fetcher = AuditFetcher(transport=_good_site_transport(), validate_dns=True)
    with pytest.raises(AuditFetchError) as excinfo:
        await fetcher.fetch_site("https://sneaky.example/")
    assert excinfo.value.blocked is True


@pytest.mark.asyncio
async def test_redirect_limit_and_content_type_and_size_cap() -> None:
    counter = {"n": 0}

    def redirect_handler(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        return httpx.Response(302, headers={"location": f"https://example.com/r{counter['n']}"})

    fetcher = AuditFetcher(transport=httpx.MockTransport(redirect_handler))
    with pytest.raises(AuditFetchError) as excinfo:
        await fetcher.fetch("https://example.com/")
    assert excinfo.value.blocked is False
    assert "redirect" in excinfo.value.message.lower()

    def pdf_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"%PDF-1.4 fake", headers={"content-type": "application/pdf"}
        )

    fetcher = AuditFetcher(transport=httpx.MockTransport(pdf_handler))
    with pytest.raises(AuditFetchError) as excinfo:
        await fetcher.fetch("https://example.com/brochure.pdf")
    assert excinfo.value.code == "audit.unsupported_content_type"

    def big_handler(request: httpx.Request) -> httpx.Response:
        return _html_response("<html><body>" + "x" * 5000 + "</body></html>")

    fetcher = AuditFetcher(transport=httpx.MockTransport(big_handler), max_response_bytes=1024)
    page = await fetcher.fetch("https://example.com/")
    assert page.truncated is True
    assert page.size_bytes <= 1024


# ---------------------------------------------------------------------------
# Service: persistence, failed reports, org isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_service_persists_and_isolates_by_org() -> None:
    session = FakeSession()
    service = AuditService(session, AuditFetcher(transport=_good_site_transport()))
    org_a, org_b = uuid.uuid4(), uuid.uuid4()

    audit = await service.create_audit(org_a, "example.com")
    assert audit.id is not None
    assert audit.status == "completed"
    assert audit.url == "https://example.com"
    assert audit.final_url in ("https://example.com", "https://example.com/")
    assert audit.pages_sampled == 11
    assert audit.created_at is not None

    assert [a.id for a in await service.list_audits(org_a)] == [audit.id]
    assert await service.list_audits(org_b) == []
    assert (await service.get_audit(org_a, audit.id)).id == audit.id
    with pytest.raises(AuditNotFound):
        await service.get_audit(org_b, audit.id)


@pytest.mark.asyncio
async def test_service_unreachable_site_persists_failed_report() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    session = FakeSession()
    service = AuditService(session, AuditFetcher(transport=httpx.MockTransport(handler)))
    audit = await service.create_audit(uuid.uuid4(), "https://down.example/")
    assert audit.status == "failed"
    assert audit.overall_score == 0.0
    assert audit.pages_sampled == 0
    assert audit.findings[0]["severity"] == "critical"
    assert len(session.rows) == 1


@pytest.mark.asyncio
async def test_service_blocked_url_persists_nothing() -> None:
    session = FakeSession()
    service = AuditService(session, AuditFetcher(transport=_good_site_transport()))
    with pytest.raises(AuditFetchError) as excinfo:
        await service.create_audit(uuid.uuid4(), "http://169.254.169.254/latest/meta-data")
    assert excinfo.value.blocked is True
    assert session.rows == []


# ---------------------------------------------------------------------------
# Route contract (router mounted at /audits, as the coordinator will)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_route_contract_and_org_isolation() -> None:
    session = FakeSession()
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    service = AuditService(session, AuditFetcher(transport=_good_site_transport()))

    app = FastAPI()
    app.include_router(audits_route.router, prefix="/audits")

    async def fake_user() -> object:
        return type("User", (), {"id": uuid.uuid4()})()

    async def fake_org(request: Request) -> uuid.UUID:
        return org_b if request.headers.get("x-org") == "b" else org_a

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_organization_id] = fake_org
    app.dependency_overrides[audits_route.get_audit_service] = lambda: service

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/audits", json={"url": "example.com"})
        assert created.status_code == 201, created.text
        report = created.json()
        assert set(report) >= {
            "id",
            "url",
            "final_url",
            "status",
            "overall_score",
            "scores",
            "findings",
            "top_fixes",
            "pages_sampled",
            "created_at",
        }
        assert set(report["scores"]) == {"content", "ux", "seo", "trust", "performance"}
        assert report["status"] == "completed"
        assert report["pages_sampled"] == 11

        listed = await client.get("/audits")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["items"]] == [report["id"]]

        fetched = await client.get(f"/audits/{report['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["id"] == report["id"]

        # Another organisation sees neither the list entry nor the report.
        other_list = await client.get("/audits", headers={"x-org": "b"})
        assert other_list.json()["items"] == []
        other_get = await client.get(f"/audits/{report['id']}", headers={"x-org": "b"})
        assert other_get.status_code == 404

        blocked = await client.post("/audits", json={"url": "http://127.0.0.1/admin"})
        assert blocked.status_code == 422

        bad_scheme = await client.post("/audits", json={"url": "ftp://example.com/"})
        assert bad_scheme.status_code == 422


def test_url_normalization() -> None:
    assert AuditCreateRequest(url="example.com").url == "https://example.com"
    assert AuditCreateRequest(url=" http://example.com/x ").url == "http://example.com/x"
    with pytest.raises(ValueError):
        AuditCreateRequest(url="ftp://example.com/")
    with pytest.raises(ValueError):
        AuditCreateRequest(url="exa mple.com")


def test_model_registered_and_migration_chain() -> None:
    from omnexa.db import Base

    assert "website_audits" in Base.metadata.tables
    migration = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "versions"
        / "0030_website_audits.py"
    ).read_text()
    assert 'revision = "0030"' in migration
    assert 'down_revision = "0029"' in migration
    assert '"website_audits"' in migration
