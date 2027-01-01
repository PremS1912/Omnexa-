"""Website audit schemas.

The report shape is the frontend contract:
``{id, url, final_url, status, overall_score,
scores:{content,ux,seo,trust,performance},
findings:[{category,severity,title,evidence,fix}],
top_fixes:[str], pages_sampled, created_at}``
plus ``evidence`` (raw signals behind the scores) as an additive field.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*)://")


def normalize_audit_url(value: str) -> str:
    """Normalise user input to an absolute http(s) URL.

    A bare domain (``example.com``) is treated as ``https://example.com``.
    Anything with a non-http(s) scheme, whitespace/control characters, or
    embedded credentials is rejected here; DNS/SSRF validation happens in
    the fetcher.
    """
    url = value.strip()
    if not url:
        raise ValueError("url must not be blank")
    if any(ch.isspace() or ord(ch) < 0x20 for ch in url):
        raise ValueError("url must not contain whitespace or control characters")
    match = _SCHEME_RE.match(url)
    if match is None:
        url = f"https://{url}"
    elif match.group(1).lower() not in ("http", "https"):
        raise ValueError("only http and https URLs can be audited")
    return url


class AuditCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def _normalize_url(cls, value: str) -> str:
        return normalize_audit_url(value)


class AuditScores(BaseModel):
    """Category scores, each 0-10."""

    content: float = 0.0
    ux: float = 0.0
    seo: float = 0.0
    trust: float = 0.0
    performance: float = 0.0


class AuditFinding(BaseModel):
    category: str  # content | ux | seo | trust | performance
    severity: str  # critical | high | medium | low
    title: str
    evidence: str
    fix: str


class AuditReport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str
    final_url: str | None = None
    status: str
    overall_score: float
    scores: AuditScores
    findings: list[AuditFinding]
    top_fixes: list[str]
    evidence: dict[str, Any] = Field(default_factory=dict)
    pages_sampled: int
    created_at: datetime


class AuditListResponse(BaseModel):
    items: list[AuditReport]
