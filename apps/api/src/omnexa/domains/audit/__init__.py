"""Website audit domain.

Deterministic, evidence-based audit of a public website: fetch the
homepage, robots.txt and sitemap.xml (plus a bounded same-host sitemap
sample) through the SSRF-guarded crawler client, then score content,
UX, SEO, trust and performance signals parsed from the HTML. No AI
provider is involved, so the same site always produces the same report.
"""
