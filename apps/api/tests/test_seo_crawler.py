"""Comprehensive tests for SEO technical crawler, rule engine, link graph, and API endpoints."""

import ipaddress
from uuid import uuid4

import pytest
from httpx import AsyncClient

from omnexa.domains.seo.client import (
    CrawlSecurityError,
    FetchResult,
    is_blocked_ip,
    validate_crawl_url,
)
from omnexa.domains.seo.graph import LinkGraphAnalyzer
from omnexa.domains.seo.parser import SEOHtmlParser, parse_page_record
from omnexa.domains.seo.robots import RobotsTxtParser, SitemapParser
from omnexa.domains.seo.rules import SEORuleEngine

# ============================================================================
# 1. SSRF and Security Unit Tests
# ============================================================================


def test_ssrf_blocked_ips() -> None:
    """Ensure private, loopback, link-local, and multicast IP ranges are blocked."""
    assert is_blocked_ip(ipaddress.ip_address("127.0.0.1"))
    assert is_blocked_ip(ipaddress.ip_address("10.0.0.1"))
    assert is_blocked_ip(ipaddress.ip_address("192.168.1.1"))
    assert is_blocked_ip(ipaddress.ip_address("172.16.0.1"))
    assert is_blocked_ip(ipaddress.ip_address("169.254.169.254"))
    assert is_blocked_ip(ipaddress.ip_address("0.0.0.0"))
    assert is_blocked_ip(ipaddress.ip_address("::1"))
    assert is_blocked_ip(ipaddress.ip_address("fc00::1"))
    assert is_blocked_ip(ipaddress.ip_address("fe80::1"))

    # Public IP should not be blocked
    assert not is_blocked_ip(ipaddress.ip_address("93.184.216.34"))
    assert not is_blocked_ip(ipaddress.ip_address("8.8.8.8"))


def test_validate_crawl_url_schemes_and_domains() -> None:
    """Ensure only http/https schemes and allowed domains are permitted."""
    with pytest.raises(CrawlSecurityError, match="Unsupported URL scheme"):
        validate_crawl_url("ftp://example.com")

    with pytest.raises(CrawlSecurityError, match="Unsupported URL scheme"):
        validate_crawl_url("file:///etc/passwd")

    # DNS validation is on by default (H2); this assertion is about
    # URL shape only, so opt out explicitly to stay hermetic.
    scheme, host, port = validate_crawl_url("https://example.com/page", validate_dns=False)
    assert scheme == "https"
    assert host == "example.com"
    assert port == 443

    # Out of scope domain
    with pytest.raises(CrawlSecurityError, match="not in allowed domains"):
        validate_crawl_url("https://malicious.com", allowed_domains={"example.com"})


# ============================================================================
# 2. Robots.txt and Sitemap Parser Tests
# ============================================================================


def test_robots_txt_parser() -> None:
    """Test robots.txt directives including disallow, allow, crawl-delay, and sitemaps."""
    robots_content = """
    User-agent: *
    Disallow: /admin/
    Disallow: /private/*
    Allow: /private/public-preview
    Crawl-delay: 2

    User-agent: Googlebot
    Disallow: /google-blocked/

    Sitemap: https://example.com/sitemap.xml
    Sitemap: https://example.com/sitemap2.xml
    """
    parser = RobotsTxtParser()
    parser.parse(robots_content)

    assert len(parser.sitemaps) == 2
    assert "https://example.com/sitemap.xml" in parser.sitemaps
    assert parser.crawl_delay == 2.0

    # User-agent matching & rules
    assert not parser.is_allowed("OmnexaBot/1.0", "https://example.com/admin/settings")
    assert not parser.is_allowed("OmnexaBot/1.0", "https://example.com/private/secret")
    assert parser.is_allowed("OmnexaBot/1.0", "https://example.com/private/public-preview")
    assert parser.is_allowed("OmnexaBot/1.0", "https://example.com/blog/post-1")


def test_sitemap_parser() -> None:
    """Test parsing standard XML urlsets and sitemap index files."""
    sitemap_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
       <url>
          <loc>https://example.com/</loc>
          <lastmod>2026-01-01</lastmod>
       </url>
       <url>
          <loc>https://example.com/about</loc>
       </url>
    </urlset>"""

    urls, sub_sitemaps = SitemapParser.parse(sitemap_xml)
    assert len(urls) == 2
    assert "https://example.com/" in urls
    assert "https://example.com/about" in urls
    assert len(sub_sitemaps) == 0

    sitemap_index_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
       <sitemap>
          <loc>https://example.com/post-sitemap.xml</loc>
       </sitemap>
    </sitemapindex>"""

    urls_idx, sub_sitemaps_idx = SitemapParser.parse(sitemap_index_xml)
    assert len(urls_idx) == 0
    assert len(sub_sitemaps_idx) == 1
    assert sub_sitemaps_idx[0] == "https://example.com/post-sitemap.xml"


# ============================================================================
# 3. Streaming HTML Parser & Feature Extraction
# ============================================================================


def test_html_parser_feature_extraction() -> None:
    """Test extracting headings, metadata, images, structured data, canonical, and links."""
    html = """<!DOCTYPE html>
    <html lang="en">
    <head>
        <title>Omnexa SEO Intelligence Engine - Technical Crawler</title>
        <meta name="description" content="A high performance technical crawler and search intelligence platform.">
        <meta name="robots" content="index, follow">
        <link rel="canonical" href="https://example.com/seo-engine">
        <link rel="alternate" hreflang="es" href="https://example.com/es/seo-engine">
        <meta property="og:title" content="Omnexa SEO Engine">
        <meta name="twitter:card" content="summary_large_image">
        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": "Omnexa SEO"
        }
        </script>
    </head>
    <body>
        <h1>Omnexa Search Engine</h1>
        <h2>Features & Architecture</h2>
        <p>Omnexa delivers deep search insights and link graph analysis.</p>
        <img src="/assets/diagram.png" alt="Architecture Diagram" width="800" height="600">
        <img src="/assets/no-alt.png">
        <a href="/docs/guide">Documentation Guide</a>
        <a href="https://external.com/partner" rel="nofollow">Partner Site</a>
        <h3>Sub feature detail</h3>
    </body>
    </html>"""

    parser = SEOHtmlParser(base_url="https://example.com/seo-engine", target_domain="example.com")
    parser.feed(html)

    assert parser.title == "Omnexa SEO Intelligence Engine - Technical Crawler"
    assert (
        parser.meta_description
        == "A high performance technical crawler and search intelligence platform."
    )
    assert parser.canonical_url == "https://example.com/seo-engine"
    assert parser.language == "en"
    assert parser.open_graph.get("og:title") == "Omnexa SEO Engine"
    assert parser.twitter_cards.get("twitter:card") == "summary_large_image"

    assert len(parser.headings) == 3
    assert parser.headings[0].level == 1
    assert parser.headings[0].text == "Omnexa Search Engine"

    assert len(parser.images) == 2
    assert parser.images[0].has_alt is True
    assert parser.images[0].alt == "Architecture Diagram"
    assert parser.images[1].has_alt is False

    assert len(parser.internal_links) == 1
    assert parser.internal_links[0].target_url == "https://example.com/docs/guide"
    assert parser.internal_links[0].is_internal is True

    assert len(parser.external_links) == 1
    assert parser.external_links[0].target_url == "https://external.com/partner"
    assert parser.external_links[0].is_nofollow is True

    fetch_res = FetchResult(
        url="https://example.com/seo-engine",
        final_url="https://example.com/seo-engine",
        status_code=200,
        body=html,
        content_type="text/html",
        content_length=len(html),
        response_time_ms=120,
    )

    page_rec = parse_page_record(fetch_res, target_domain="example.com", depth=0)
    assert page_rec.is_indexable is True
    assert page_rec.h1_count == 1
    assert page_rec.missing_h1 is False
    assert page_rec.multiple_h1 is False
    assert page_rec.images_missing_alt_count == 1
    assert "SoftwareApplication" in page_rec.structured_data_types
    assert page_rec.structured_data_valid is True


# ============================================================================
# 4. Declarative Rule Engine and Score Weighting
# ============================================================================


def test_rule_engine_evaluation() -> None:
    """Test rule engine scoring, issue detection, and deductions across multiple pages."""
    rule_engine = SEORuleEngine()

    page_good = parse_page_record(
        FetchResult(
            url="https://example.com/",
            final_url="https://example.com/",
            status_code=200,
            body="""<html><head><title>Optimal Page Title For Search Engines</title>
            <meta name="description" content="This is an optimal description between 50 and 160 characters long.">
            <link rel="canonical" href="https://example.com/"></head>
            <body><h1>Main Title</h1><p>Content with reasonable length and keywords.</p></body></html>""",
            content_type="text/html",
            response_time_ms=150,
        ),
        target_domain="example.com",
        depth=0,
    )

    page_bad_404 = parse_page_record(
        FetchResult(
            url="https://example.com/bad-page",
            final_url="https://example.com/bad-page",
            status_code=404,
            body="<html><body>404 Not Found</body></html>",
            content_type="text/html",
            response_time_ms=1500,
        ),
        target_domain="example.com",
        depth=1,
    )

    page_bad_content = parse_page_record(
        FetchResult(
            url="https://example.com/bad-content",
            final_url="https://example.com/bad-content",
            status_code=200,
            body="""<html><head><meta name="robots" content="noindex"></head>
            <body><h3>Skipped Heading Directly</h3><img src="/test.png"></body></html>""",
            content_type="text/html",
            response_time_ms=50,
        ),
        target_domain="example.com",
        depth=1,
    )

    issues, seo_score, category_scores, summary = rule_engine.evaluate(
        [page_good, page_bad_404, page_bad_content]
    )

    assert len(issues) > 0
    rule_ids = {iss.rule_id for iss in issues}
    assert "RESP_CLIENT_ERROR_4XX" in rule_ids
    assert "META_TITLE_MISSING" in rule_ids
    assert "HEAD_H1_MISSING" in rule_ids
    assert "IMG_MISSING_ALT" in rule_ids

    assert seo_score < 100.0
    assert "response" in category_scores
    assert "metadata" in category_scores
    assert summary["total_pages"] == 3


# ============================================================================
# 5. Link Graph Analysis
# ============================================================================


def test_link_graph_analyzer() -> None:
    """Test orphan page detection, broken link detection, and inlink aggregation."""
    page_home = parse_page_record(
        FetchResult(
            url="https://example.com/",
            final_url="https://example.com/",
            status_code=200,
            body="""<html><body><a href="https://example.com/about">About</a>
            <a href="https://example.com/broken">Broken Page</a></body></html>""",
        ),
        target_domain="example.com",
    )

    page_about = parse_page_record(
        FetchResult(
            url="https://example.com/about",
            final_url="https://example.com/about",
            status_code=200,
            body="""<html><body><a href="https://example.com/">Home</a></body></html>""",
        ),
        target_domain="example.com",
    )

    page_orphan = parse_page_record(
        FetchResult(
            url="https://example.com/orphan-article",
            final_url="https://example.com/orphan-article",
            status_code=200,
            body="""<html><body><h1>Orphan Article</h1></body></html>""",
        ),
        target_domain="example.com",
        discovery_source="sitemap",
    )

    page_broken = parse_page_record(
        FetchResult(
            url="https://example.com/broken",
            final_url="https://example.com/broken",
            status_code=404,
            body="""<html><body>404 Not Found</body></html>""",
        ),
        target_domain="example.com",
    )

    analyzer = LinkGraphAnalyzer([page_home, page_about, page_orphan, page_broken])
    graph_summary = analyzer.analyze()

    assert "https://example.com/orphan-article" in graph_summary.orphan_pages
    assert len(graph_summary.broken_internal_links) == 1
    assert graph_summary.broken_internal_links[0]["target_url"] == "https://example.com/broken"
    assert page_home.inlinks_count >= 1
    assert page_about.inlinks_count >= 1
    assert page_orphan.inlinks_count == 0


# ============================================================================
# 6. REST API Endpoints & Multi-Tenant Isolation
# ============================================================================


@pytest.mark.asyncio
async def test_seo_crawler_api_lifecycle(async_client: AsyncClient) -> None:
    """Test crawl creation, execution, page/link/issue queries, link graph, and comparison."""
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"seo_user_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 1. Create a crawl
    create_res = await async_client.post(
        "/api/v1/seo/crawls",
        json={
            "target_domain": "example.com",
            "seed_urls": ["https://example.com/"],
            "max_pages": 10,
            "max_depth": 2,
        },
        headers=auth_headers,
    )
    assert create_res.status_code == 201
    crawl_data = create_res.json()
    crawl_id = crawl_data["id"]
    assert crawl_data["target_domain"] == "example.com"
    assert crawl_data["status"] == "queued"

    # 2. List crawls
    list_res = await async_client.get("/api/v1/seo/crawls", headers=auth_headers)
    assert list_res.status_code == 200
    items = list_res.json()["items"]
    assert len(items) >= 1
    assert any(c["id"] == crawl_id for c in items)

    # 3. Get crawl details
    get_res = await async_client.get(f"/api/v1/seo/crawls/{crawl_id}", headers=auth_headers)
    assert get_res.status_code == 200
    assert get_res.json()["id"] == crawl_id

    # 4. Query pages, links, issues, and graph
    pages_res = await async_client.get(f"/api/v1/seo/crawls/{crawl_id}/pages", headers=auth_headers)
    assert pages_res.status_code == 200
    assert "items" in pages_res.json()

    links_res = await async_client.get(f"/api/v1/seo/crawls/{crawl_id}/links", headers=auth_headers)
    assert links_res.status_code == 200
    assert "items" in links_res.json()

    issues_res = await async_client.get(
        f"/api/v1/seo/crawls/{crawl_id}/issues", headers=auth_headers
    )
    assert issues_res.status_code == 200
    assert "items" in issues_res.json()

    graph_res = await async_client.get(f"/api/v1/seo/crawls/{crawl_id}/graph", headers=auth_headers)
    assert graph_res.status_code == 200
    assert "orphan_pages" in graph_res.json()


@pytest.mark.asyncio
async def test_seo_tenant_isolation(async_client: AsyncClient) -> None:
    """Ensure Organization A cannot access or query crawls created by Organization B."""
    # Org A
    reg_a = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"orgA_seo_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token_a = reg_a.json()["tokens"]["access_token"]

    # Org B
    reg_b = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"orgB_seo_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token_b = reg_b.json()["tokens"]["access_token"]

    # Org A creates crawl
    res_a = await async_client.post(
        "/api/v1/seo/crawls",
        json={"target_domain": "orga-site.com", "seed_urls": ["https://orga-site.com/"]},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    crawl_a_id = res_a.json()["id"]

    # Org B attempts to fetch Org A's crawl
    res_b_get = await async_client.get(
        f"/api/v1/seo/crawls/{crawl_a_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_b_get.status_code == 404

    # Org B lists crawls - should not see Org A's crawl
    res_b_list = await async_client.get(
        "/api/v1/seo/crawls",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_b_list.status_code == 200
    b_crawl_ids = [c["id"] for c in res_b_list.json()["items"]]
    assert crawl_a_id not in b_crawl_ids


@pytest.mark.asyncio
async def test_seo_crawl_compare_endpoint(async_client: AsyncClient) -> None:
    """Test comparing two crawls for regression diffing."""
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"seo_diff_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # Crawl A
    res_a = await async_client.post(
        "/api/v1/seo/crawls",
        json={"target_domain": "example.com", "seed_urls": ["https://example.com/"]},
        headers=auth_headers,
    )
    crawl_a_id = res_a.json()["id"]

    # Crawl B
    res_b = await async_client.post(
        "/api/v1/seo/crawls",
        json={"target_domain": "example.com", "seed_urls": ["https://example.com/"]},
        headers=auth_headers,
    )
    crawl_b_id = res_b.json()["id"]

    compare_res = await async_client.get(
        f"/api/v1/seo/compare?crawl_a_id={crawl_a_id}&crawl_b_id={crawl_b_id}",
        headers=auth_headers,
    )
    assert compare_res.status_code == 200
    diff_data = compare_res.json()
    assert diff_data["crawl_a_id"] == crawl_a_id
    assert diff_data["crawl_b_id"] == crawl_b_id
    assert "score_diff" in diff_data
    assert "new_issues" in diff_data
    assert "resolved_issues" in diff_data


# ============================================================================
# 7. In-Depth Security & SSRF Edge-Case Tests
# ============================================================================


def test_ssrf_strict_url_validation() -> None:
    """Test blocking of localhost, IP literals, credentials, bad ports, and malformed targets."""
    # Loopback and private IP literals
    for bad_url in [
        "http://127.0.0.1/admin",
        "http://localhost/secret",
        "http://0.0.0.0/internal",
        "http://10.0.0.1/api",
        "http://192.168.1.1/router",
        "http://172.16.0.1/vpc",
        "http://169.254.169.254/latest/meta-data",
        "http://100.64.0.1/cgnat",
        "http://[::1]/status",
        "http://[fc00::1]/private",
        "http://[fe80::1]/linklocal",
    ]:
        with pytest.raises(CrawlSecurityError):
            validate_crawl_url(bad_url)

    # Embedded credentials
    with pytest.raises(CrawlSecurityError, match="embedded credentials"):
        validate_crawl_url("http://user:pass@example.com/login")

    # Non-standard / internal ports
    with pytest.raises(CrawlSecurityError, match="not permitted"):
        validate_crawl_url("http://example.com:22/ssh")

    with pytest.raises(CrawlSecurityError, match="not permitted"):
        validate_crawl_url("http://example.com:5432/db")

    with pytest.raises(CrawlSecurityError, match="not permitted"):
        validate_crawl_url("http://example.com:6379/redis")


def test_dns_rebinding_ssrf_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure hostnames resolving to private IP ranges are rejected by DNS resolution."""
    import socket

    from omnexa.domains.seo.client import resolve_and_validate_host

    # Mock getaddrinfo returning private IP for a domain
    def mock_getaddrinfo(host: str, port: int, **kwargs: object) -> list[tuple]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", mock_getaddrinfo)

    with pytest.raises(CrawlSecurityError, match="resolves to blocked private address"):
        resolve_and_validate_host("sneaky-ssrf-domain.com")


# ============================================================================
# 8. Advanced SEO Rules, Reciprocity & Graph Verification
# ============================================================================


def test_rules_duplicate_detection_and_hreflang() -> None:
    """Test cross-page title/description duplication and missing hreflang return tags."""
    rule_engine = SEORuleEngine()

    p1 = parse_page_record(
        FetchResult(
            url="https://example.com/en/page1",
            final_url="https://example.com/en/page1",
            status_code=200,
            body="""<html><head><title>Identical Page Title</title>
            <meta name="description" content="Identical Meta Description Here.">
            <link rel="alternate" hreflang="es" href="https://example.com/es/page1">
            </head><body><h1>Header One</h1><p>Unique content paragraph number one for this page.</p></body></html>""",
        ),
        target_domain="example.com",
    )

    p2 = parse_page_record(
        FetchResult(
            url="https://example.com/en/page2",
            final_url="https://example.com/en/page2",
            status_code=200,
            body="""<html><head><title>Identical Page Title</title>
            <meta name="description" content="Identical Meta Description Here.">
            </head><body><h1>Header One</h1><p>Unique content paragraph number two for another page.</p></body></html>""",
        ),
        target_domain="example.com",
    )

    p_es = parse_page_record(
        FetchResult(
            url="https://example.com/es/page1",
            final_url="https://example.com/es/page1",
            status_code=200,
            body="""<html><head><title>Spanish Page Title</title>
            <meta name="description" content="Spanish Description.">
            <!-- Missing return hreflang to /en/page1 -->
            </head><body><h1>Spanish Header</h1><p>Contenido en español para la pagina.</p></body></html>""",
        ),
        target_domain="example.com",
    )

    issues, score, cat_scores, _ = rule_engine.evaluate([p1, p2, p_es])
    rule_ids = {i.rule_id for i in issues}

    assert "META_DUPLICATE_TITLE" in rule_ids
    assert "META_DUPLICATE_DESC" in rule_ids
    assert "I18N_HREFLANG_MISSING_RETURN" in rule_ids


# ============================================================================
# 9. Cancellation & Deletion Lifecycle API Tests
# ============================================================================


@pytest.mark.asyncio
async def test_seo_cancellation_and_deletion(async_client: AsyncClient) -> None:
    """Test cancelling an active crawl and deleting crawl records."""
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": f"seo_lifecycle_{uuid4().hex[:6]}@example.com", "password": "password123"},
    )
    token = reg.json()["tokens"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    create_res = await async_client.post(
        "/api/v1/seo/crawls",
        json={"target_domain": "example.com", "seed_urls": ["https://example.com/"]},
        headers=auth_headers,
    )
    crawl_id = create_res.json()["id"]

    # Cancel
    cancel_res = await async_client.post(
        f"/api/v1/seo/crawls/{crawl_id}/cancel", headers=auth_headers
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Delete
    del_res = await async_client.delete(f"/api/v1/seo/crawls/{crawl_id}", headers=auth_headers)
    assert del_res.status_code == 204

    # Confirm not found after deletion
    get_res = await async_client.get(f"/api/v1/seo/crawls/{crawl_id}", headers=auth_headers)
    assert get_res.status_code == 404
