"""Grounded Content Brief and Draft Generation Engine (Phase 23)."""

from __future__ import annotations

import re
from typing import Any

from omnexa.core.config import settings
from omnexa.domains.ai_gateway.exceptions import ProviderNotConfigured
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.content.schemas import (
    ContentBriefCreate,
    ContentCitationCreate,
)
from omnexa.domains.opportunities.models import OpportunityModel


class ContentGenerator:
    """Orchestrates grounded content brief compilation and draft synthesis."""

    def __init__(self, gateway_service: GatewayService | None = None) -> None:
        self.gateway_service = gateway_service

    def compile_brief_from_opportunity(
        self,
        opportunity: OpportunityModel,
        *,
        target_audience: str | None = None,
        tone: str = "professional",
        target_word_count: int = 1500,
    ) -> ContentBriefCreate:
        """Compile a structured content brief grounded in opportunity findings and evidence."""
        # Extract keywords and entities from opportunity
        primary_kws: list[str] = []
        secondary_kws: list[str] = []
        competitor_urls: list[str] = []
        key_takeaways: list[str] = []
        soundness_flags: list[str] = ["opportunity_grounded"]

        # Extract from affected entities
        for entity in opportunity.affected_entities or []:
            if isinstance(entity, str):
                if entity.startswith("http"):
                    competitor_urls.append(entity)
                elif len(primary_kws) < 3:
                    primary_kws.append(entity)
                else:
                    secondary_kws.append(entity)
            elif isinstance(entity, dict):
                val = (
                    entity.get("keyword")
                    or entity.get("topic")
                    or entity.get("url")
                    or entity.get("name")
                )
                if val:
                    if str(val).startswith("http"):
                        competitor_urls.append(str(val))
                    elif len(primary_kws) < 3:
                        primary_kws.append(str(val))
                    else:
                        secondary_kws.append(str(val))

        if not primary_kws:
            # Derive from title
            clean_title = re.sub(
                r"^(Create|Optimize|Publish|Target|Address)\s+", "", opportunity.title, flags=re.I
            )
            primary_kws.append(clean_title)

        # Extract evidence insights for takeaways
        for ev in opportunity.evidences or []:
            finding = ev.finding_type.replace("_", " ").title()
            source = ev.source_domain.upper()
            takeaway = f"Address {finding} detected via {source} intelligence."
            if takeaway not in key_takeaways:
                key_takeaways.append(takeaway)

        if not key_takeaways:
            key_takeaways.append(f"Deliver actionable insights addressing: {opportunity.rationale}")

        # Determine target intent
        title_lower = opportunity.title.lower()
        if any(term in title_lower for term in ["vs", "versus", "best", "review", "comparison"]):
            target_intent = "commercial"
        elif any(term in title_lower for term in ["buy", "pricing", "signup", "demo", "cost"]):
            target_intent = "transactional"
        else:
            target_intent = "informational"

        topic = primary_kws[0] if primary_kws else opportunity.title

        # Build structured outline
        outline = [
            {
                "section_title": "Introduction & Context",
                "level": 1,
                "key_points": [
                    f"Introduce {topic} and current landscape relevance",
                    "Outline core challenges and business context",
                ],
                "target_word_count": max(150, int(target_word_count * 0.15)),
            },
            {
                "section_title": f"Key Findings & Strategic Analysis of {topic}",
                "level": 2,
                "key_points": key_takeaways[:3],
                "target_word_count": max(400, int(target_word_count * 0.40)),
            },
            {
                "section_title": "Actionable Implementation & Best Practices",
                "level": 2,
                "key_points": [
                    "Step-by-step guidance for execution",
                    "Common pitfalls to avoid",
                ],
                "target_word_count": max(350, int(target_word_count * 0.30)),
            },
            {
                "section_title": "Conclusion & Next Steps",
                "level": 1,
                "key_points": [
                    "Summary of core takeaways",
                    "Action plan and measurability",
                ],
                "target_word_count": max(100, int(target_word_count * 0.15)),
            },
        ]

        audience = target_audience or f"Practitioners and decision makers interested in {topic}"

        return ContentBriefCreate(
            opportunity_id=opportunity.id,
            title=f"Guide: {opportunity.title}",
            topic=topic,
            target_audience=audience,
            target_intent=target_intent,
            primary_keywords=primary_kws,
            secondary_keywords=secondary_kws,
            competitor_urls=competitor_urls,
            outline=outline,
            tone=tone,
            target_word_count=target_word_count,
            key_takeaways=key_takeaways,
            internal_link_suggestions=[],
            external_link_suggestions=[],
            soundness_flags=soundness_flags,
            status="draft",
            metadata={"generated_from": "opportunity_engine", "opportunity_kind": opportunity.kind},
        )

    async def generate_grounded_draft(
        self,
        brief_title: str,
        topic: str,
        target_audience: str,
        target_intent: str,
        tone: str,
        primary_keywords: list[str],
        secondary_keywords: list[str],
        outline: list[dict[str, Any]],
        key_takeaways: list[str],
        evidence_sources: list[dict[str, Any]],
        *,
        custom_instructions: str | None = None,
        model_role: str = "reasoning",
        temperature: float = 0.7,
        max_tokens: int = 4000,
    ) -> tuple[str, str, list[ContentCitationCreate]]:
        """Generate draft markdown via Gateway with structural citations grounded in evidence."""
        # Assemble grounded prompt
        evidence_prompt_lines = []
        citations_to_create: list[ContentCitationCreate] = []

        for idx, ev in enumerate(evidence_sources, start=1):
            src_title = ev.get("source_title", f"Evidence Source #{idx}")
            src_excerpt = ev.get("source_excerpt", "")
            src_domain = ev.get("source_domain", "external")
            evidence_prompt_lines.append(f"[{idx}] {src_title} ({src_domain}): {src_excerpt}")

        evidence_block = (
            "\n".join(evidence_prompt_lines)
            if evidence_prompt_lines
            else "No specific evidence provided."
        )

        outline_text = "\n".join(
            f"- {sec.get('section_title')}: {', '.join(sec.get('key_points', []))}"
            for sec in outline
        )

        system_prompt = (
            "You are Omnexa's Grounded Content Intelligence Engine. Write high-quality, evidence-backed, "
            "comprehensive content strictly adhering to the provided brief, outline, and verified evidence sources.\n"
            "Ground every factual claim in the provided evidence. Do not fabricate citations or facts."
        )

        user_prompt = f"""Title: {brief_title}
Topic: {topic}
Target Audience: {target_audience}
Search Intent: {target_intent}
Tone: {tone}
Primary Keywords: {", ".join(primary_keywords)}
Secondary Keywords: {", ".join(secondary_keywords)}

Structured Outline:
{outline_text}

Core Takeaways to cover:
{chr(10).join("- " + t for t in key_takeaways)}

Verified Evidence Sources:
{evidence_block}

Instructions:
{custom_instructions or "Write a complete, well-structured, engaging markdown article adhering to the outline."}
Format with markdown headings (# for title, ## for main sections, ### for subsections).
"""

        body_markdown = ""
        if self.gateway_service is not None:
            provider = self.gateway_service.default_provider
            if provider is None:
                # No real provider configured (e.g. production without
                # AI_PROVIDER): fail closed instead of drafting from a
                # template and presenting it as AI-generated content.
                raise ProviderNotConfigured(
                    provider="content",
                    detail=self.gateway_service.unavailable_reason
                    or "No AI provider is configured for content generation.",
                )
            chat_req = ChatCompletionRequest(
                model=self.gateway_service.default_model or model_role,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            try:
                resp = await self.gateway_service.chat(provider, chat_req)
                body_markdown = resp.content
            except ProviderNotConfigured:
                raise
            except Exception:
                if settings.is_production:
                    raise
                # Development/test only: deterministic template fallback.
                body_markdown = ""
        elif settings.is_production:
            raise ProviderNotConfigured(
                provider="content",
                detail=(
                    "No AI provider is configured for content generation. "
                    "Set AI_PROVIDER/AI_BASE_URL/AI_MODEL for a real provider."
                ),
            )

        if not body_markdown:
            if settings.is_production:
                # Empty provider reply in production is an honest failure,
                # never silently replaced with template content.
                raise ProviderNotConfigured(
                    provider="content",
                    detail="AI provider returned an empty draft; refusing to substitute template content in production.",
                )
            # Deterministic markdown generator: development/test only (see above)
            p_kw_str = ", ".join(primary_keywords)
            body_parts = [
                f"# {brief_title}\n",
                f"Understanding **{topic}** has become essential for {target_audience}. "
                f"In this guide, we examine key strategies, insights, and actionable steps focusing on {p_kw_str}.\n",
            ]
            for sec in outline:
                sec_title = sec.get("section_title", "Section")
                body_parts.append(f"\n## {sec_title}\n")
                for pt in sec.get("key_points", []):
                    body_parts.append(f"{pt}.\n")

            body_parts.append("\n## Summary and Next Steps\n")
            body_parts.append(
                f"In summary, addressing {topic} requires deliberate execution. Key focus areas include {p_kw_str}.\n"
            )
            body_markdown = "\n".join(body_parts)

        # Synthesize summary
        summary = f"Comprehensive guide on {topic} for {target_audience}, focusing on {', '.join(primary_keywords)}."

        # Map structural citations
        for ev in evidence_sources:
            src_excerpt = ev.get("source_excerpt") or ev.get("source_title", "")
            claim_text = f"Key observation for {topic}: {src_excerpt}"
            citations_to_create.append(
                ContentCitationCreate(
                    source_domain=ev.get("source_domain", "opportunity"),
                    source_id=str(ev.get("source_id") or ""),
                    source_title=ev.get("source_title", f"Evidence for {topic}"),
                    source_url=ev.get("source_url"),
                    source_excerpt=src_excerpt,
                    claim_text=claim_text,
                    anchor_location=ev.get("anchor_location", "Key Findings"),
                    # Verified only when the evidence itself says so;
                    # unknown confidence is 0, not a fabricated 1.0.
                    is_verified=bool(ev.get("is_verified", False)),
                    confidence_score=float(ev.get("confidence_score", 0.0)),
                )
            )

        return body_markdown, summary, citations_to_create
