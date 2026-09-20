"""Grounding and Citation Verification Engine for Phase 23 Content Intelligence."""

from __future__ import annotations

import re
from typing import Any

from omnexa.domains.content.schemas import (
    ClaimGroundingResult,
    GroundingEvaluationResponse,
)


def extract_claims(text: str) -> list[str]:
    """Extract individual sentences and factual statements from markdown prose."""
    cleaned = re.sub(r'#+\s*', '', text)
    cleaned = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', cleaned)
    cleaned = re.sub(r'[*_`]', '', cleaned)
    cleaned = re.sub(r'^\s*[-*+]\s+', '', cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r'^\s*\d+\.\s+', '', cleaned, flags=re.MULTILINE)

    raw_sentences = re.split(r'(?<=[.!?])\s+', cleaned)
    claims: list[str] = []
    for s in raw_sentences:
        s = s.strip()
        if len(s.split()) >= 4 and len(s) >= 20:
            claims.append(s)
    return claims


def _calculate_evidence_overlap(claim: str, source_text: str) -> tuple[float, bool]:
    """Calculate token overlap between claim and source evidence text."""

    def tokenize(t: str) -> set[str]:
        words = re.findall(r'\b[a-zA-Z0-9_\-]{3,}\b', t.lower())
        stopwords = {
            'the',
            'and',
            'for',
            'that',
            'this',
            'with',
            'from',
            'have',
            'are',
            'was',
            'were',
            'will',
            'been',
            'can',
            'should',
            'would',
            'could',
            'about',
            'into',
            'over',
            'more',
            'most',
            'such',
            'what',
            'when',
            'where',
            'which',
            'who',
            'why',
            'how',
            'than',
            'them',
            'then',
        }
        return {w for w in words if w not in stopwords}

    claim_tokens = tokenize(claim)
    source_tokens = tokenize(source_text)

    if not claim_tokens or not source_tokens:
        return 0.0, False

    intersection = claim_tokens.intersection(source_tokens)
    overlap_ratio = len(intersection) / len(claim_tokens)

    is_grounded = overlap_ratio >= 0.30 or len(intersection) >= 3
    confidence = min(1.0, round(overlap_ratio * 1.2, 2))
    return confidence, is_grounded


def evaluate_text_grounding(
    text: str,
    evidence_sources: list[dict[str, Any]],
) -> GroundingEvaluationResponse:
    """Evaluate grounding of text content against a set of evidence sources."""
    claims = extract_claims(text)
    if not claims:
        return GroundingEvaluationResponse(
            grounding_score=0.0,
            grounded_status='ungrounded',
            total_claims_evaluated=0,
            grounded_claims_count=0,
            ungrounded_claims_count=0,
            claims=[],
            soundness_flags=['no_claims_detected', 'ungrounded_content'],
        )

    if not evidence_sources:
        claim_results = [
            ClaimGroundingResult(
                claim_text=c,
                is_grounded=False,
                feedback='No supporting evidence source provided.',
                confidence_score=0.0,
            )
            for c in claims
        ]
        return GroundingEvaluationResponse(
            grounding_score=0.0,
            grounded_status='ungrounded',
            total_claims_evaluated=len(claims),
            grounded_claims_count=0,
            ungrounded_claims_count=len(claims),
            claims=claim_results,
            soundness_flags=['no_evidence_sources_provided', 'ungrounded_content'],
        )

    claim_results = []
    grounded_count = 0
    soundness_flags: list[str] = []

    for claim in claims:
        best_match_src: dict[str, Any] | None = None
        best_confidence = 0.0
        is_grounded = False

        for src in evidence_sources:
            src_text = f'{src.get("source_title", "")} {src.get("source_excerpt", "")} {src.get("finding_type", "")} {src.get("metrics", "")}'
            conf, grounded = _calculate_evidence_overlap(claim, src_text)
            if conf > best_confidence:
                best_confidence = conf
                best_match_src = src
                is_grounded = grounded

        if is_grounded and best_match_src is not None:
            grounded_count += 1
            claim_results.append(
                ClaimGroundingResult(
                    claim_text=claim,
                    is_grounded=True,
                    evidence_found=best_match_src.get('source_excerpt')
                    or best_match_src.get('source_title'),
                    source_domain=best_match_src.get('source_domain'),
                    source_id=str(best_match_src.get('source_id') or ''),
                    confidence_score=best_confidence,
                    feedback='Claim verified against evidence source.',
                )
            )
        else:
            claim_results.append(
                ClaimGroundingResult(
                    claim_text=claim,
                    is_grounded=False,
                    feedback='Claim could not be substantiated by provided evidence sources.',
                    confidence_score=best_confidence,
                )
            )

    ungrounded_count = len(claims) - grounded_count
    grounding_score = round(grounded_count / len(claims), 2)

    if grounding_score >= 0.85:
        grounded_status = 'grounded'
    elif grounding_score >= 0.40:
        grounded_status = 'partially_grounded'
        soundness_flags.append('partially_grounded_claims')
    else:
        grounded_status = 'ungrounded'
        soundness_flags.append('ungrounded_claims_detected')

    if ungrounded_count > 0:
        soundness_flags.append(f'{ungrounded_count}_unsupported_claims')

    return GroundingEvaluationResponse(
        grounding_score=grounding_score,
        grounded_status=grounded_status,
        total_claims_evaluated=len(claims),
        grounded_claims_count=grounded_count,
        ungrounded_claims_count=ungrounded_count,
        claims=claim_results,
        soundness_flags=soundness_flags,
    )
