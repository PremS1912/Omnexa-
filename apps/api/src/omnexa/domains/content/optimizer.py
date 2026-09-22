"""Content Optimization & SEO Analysis Engine for Phase 23 Content Intelligence."""

from __future__ import annotations

import re
from typing import Any

from omnexa.domains.content.schemas import ContentOptimizationResponse


def _count_syllables(word: str) -> int:
    """Estimate syllable count for readability calculation."""
    word = word.lower().strip()
    if len(word) <= 3:
        return 1
    word = re.sub(r"(?:[^laeiouy]|ed|es|e)$", "", word)
    word = re.sub(r"^y", "", word)
    matches = re.findall(r"[aeiouy]{1,2}", word)
    return max(1, len(matches))


def calculate_readability(text: str) -> tuple[float, dict[str, Any]]:
    """Calculate Flesch Reading Ease score."""
    cleaned = re.sub(r"#+\s*", "", text)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", cleaned) if s.strip()]
    words = [w.strip() for w in re.findall(r"\b[a-zA-Z]+\b", text) if w.strip()]

    if not words or not sentences:
        return 50.0, {"words": 0, "sentences": 0, "syllables": 0, "flesch_reading_ease": 50.0}

    syllables = sum(_count_syllables(w) for w in words)
    words_per_sent = len(words) / max(1, len(sentences))
    syllables_per_word = syllables / max(1, len(words))

    # Flesch Reading Ease formula
    score = 206.835 - (1.015 * words_per_sent) - (84.6 * syllables_per_word)
    clamped_score = max(5.0, min(100.0, round(score, 1)))

    return clamped_score, {
        "word_count": len(words),
        "sentence_count": len(sentences),
        "avg_words_per_sentence": round(words_per_sent, 1),
        "flesch_reading_ease": clamped_score,
    }


def evaluate_keywords(
    text: str,
    primary_keywords: list[str],
    secondary_keywords: list[str],
) -> tuple[float, dict[str, Any], list[str]]:
    """Evaluate primary & secondary keyword presence, distribution and density."""
    recommendations: list[str] = []
    text_lower = text.lower()
    total_words = max(1, len(re.findall(r"\b\w+\b", text_lower)))

    primary_coverage = 0
    primary_densities: dict[str, float] = {}

    for kw in primary_keywords:
        kw_clean = kw.lower().strip()
        if not kw_clean:
            continue
        count = len(re.findall(r"\b" + re.escape(kw_clean) + r"\b", text_lower))
        density = (count * len(kw_clean.split()) / total_words) * 100.0
        primary_densities[kw] = round(density, 2)
        if count > 0:
            primary_coverage += 1
            if density > 3.5:
                recommendations.append(
                    f'Primary keyword "{kw}" may be over-optimized ({density:.1f}% density).'
                )
        else:
            recommendations.append(f'Primary keyword "{kw}" is missing from the draft body.')

    secondary_coverage = 0
    for kw in secondary_keywords:
        kw_clean = kw.lower().strip()
        if not kw_clean:
            continue
        count = len(re.findall(r"\b" + re.escape(kw_clean) + r"\b", text_lower))
        if count > 0:
            secondary_coverage += 1
        else:
            recommendations.append(f'Consider mentioning secondary keyword "{kw}".')

    p_total = len(primary_keywords)
    s_total = len(secondary_keywords)
    p_score = (primary_coverage / max(1, p_total)) * 70.0 if p_total > 0 else 70.0
    s_score = (secondary_coverage / max(1, s_total)) * 30.0 if s_total > 0 else 30.0
    keyword_score = max(0.0, min(100.0, round(p_score + s_score, 1)))

    return (
        keyword_score,
        {
            "primary_coverage": primary_coverage,
            "primary_total": p_total,
            "secondary_coverage": secondary_coverage,
            "secondary_total": s_total,
            "primary_densities": primary_densities,
        },
        recommendations,
    )


def evaluate_structure(text: str) -> tuple[float, dict[str, Any], list[str]]:
    """Evaluate headings hierarchy (H1, H2, H3), paragraphs, and list formatting."""
    recommendations: list[str] = []
    h1_count = len(re.findall(r"^#\s+.*$", text, flags=re.MULTILINE))
    h2_count = len(re.findall(r"^##\s+.*$", text, flags=re.MULTILINE))
    h3_count = len(re.findall(r"^###\s+.*$", text, flags=re.MULTILINE))
    bullet_count = len(re.findall(r"^\s*[-*+]\s+.*$", text, flags=re.MULTILINE))

    score = 100.0
    if h1_count == 0:
        score -= 20.0
        recommendations.append("Missing top-level H1 heading.")
    elif h1_count > 1:
        score -= 10.0
        recommendations.append("Multiple H1 headings found; prefer a single H1 for clarity.")

    if h2_count < 2:
        score -= 20.0
        recommendations.append("Add at least 2 H2 section headings to structure the narrative.")

    if bullet_count == 0 and len(text.split()) > 400:
        score -= 10.0
        recommendations.append("Consider using bullet lists or callouts to improve scannability.")

    structure_score = max(0.0, min(100.0, round(score, 1)))
    return (
        structure_score,
        {
            "h1_count": h1_count,
            "h2_count": h2_count,
            "h3_count": h3_count,
            "bullet_points": bullet_count,
        },
        recommendations,
    )


def evaluate_intent(text: str, target_intent: str) -> tuple[float, dict[str, Any], list[str]]:
    """Evaluate alignment with search intent (informational, commercial, transactional)."""
    recommendations: list[str] = []
    text_lower = text.lower()
    intent_keywords = {
        "informational": [
            "how to",
            "what is",
            "guide",
            "overview",
            "explained",
            "tips",
            "understanding",
            "tutorial",
        ],
        "commercial": [
            "best",
            "top",
            "vs",
            "versus",
            "review",
            "comparison",
            "features",
            "alternatives",
        ],
        "transactional": [
            "pricing",
            "buy",
            "get started",
            "sign up",
            "cost",
            "plans",
            "order",
            "trial",
        ],
        "navigational": ["login", "portal", "dashboard", "official", "download"],
    }
    expected = intent_keywords.get(target_intent.lower(), intent_keywords["informational"])
    matches = [kw for kw in expected if kw in text_lower]

    if matches:
        score = min(100.0, 60.0 + len(matches) * 15.0)
    else:
        score = 40.0
        recommendations.append(
            f'Align content phrasing more closely with "{target_intent}" search intent.'
        )

    return (
        round(score, 1),
        {"target_intent": target_intent, "intent_signals_found": matches},
        recommendations,
    )


def optimize_content(
    text: str,
    *,
    primary_keywords: list[str] | None = None,
    secondary_keywords: list[str] | None = None,
    target_intent: str = "informational",
    target_word_count: int = 1500,
    citation_count: int = 0,
) -> ContentOptimizationResponse:
    """Run full optimization pipeline and compute composite content quality score."""
    p_kws = primary_keywords or []
    s_kws = secondary_keywords or []

    readability_score, read_data = calculate_readability(text)
    keyword_score, kw_data, kw_recs = evaluate_keywords(text, p_kws, s_kws)
    structure_score, struct_data, struct_recs = evaluate_structure(text)
    intent_score, intent_data, intent_recs = evaluate_intent(text, target_intent)

    # Citation density score
    words = max(1, len(re.findall(r"\b\w+\b", text)))
    expected_citations = max(1, words // 300)
    citation_score = min(100.0, round((citation_count / expected_citations) * 100.0, 1))

    all_recommendations = kw_recs + struct_recs + intent_recs
    if words < (target_word_count * 0.7):
        all_recommendations.append(
            f"Current word count ({words}) is below target ({target_word_count})."
        )
    elif words > (target_word_count * 1.4):
        all_recommendations.append(
            f"Current word count ({words}) significantly exceeds target ({target_word_count})."
        )

    if citation_count == 0 and words > 200:
        all_recommendations.append("No structural citations attached. Add verifiable data sources.")

    # Weighted overall score
    overall = (
        (readability_score * 0.20)
        + (keyword_score * 0.30)
        + (structure_score * 0.20)
        + (intent_score * 0.15)
        + (citation_score * 0.15)
    )
    overall_score = max(0.0, min(100.0, round(overall, 1)))

    breakdown = {
        "readability": read_data,
        "keywords": kw_data,
        "structure": struct_data,
        "intent": intent_data,
        "citations": {
            "citation_count": citation_count,
            "expected_citations": expected_citations,
            "citation_score": citation_score,
        },
        "word_count": words,
        "target_word_count": target_word_count,
    }

    return ContentOptimizationResponse(
        overall_score=overall_score,
        readability_score=readability_score,
        keyword_score=keyword_score,
        structure_score=structure_score,
        intent_score=intent_score,
        citation_score=citation_score,
        breakdown=breakdown,
        recommendations=all_recommendations,
    )
