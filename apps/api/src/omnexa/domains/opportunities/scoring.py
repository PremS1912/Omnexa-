"""Deterministic Scoring & Soundness Rules for Daily Opportunity Engine (Phase 22)."""

from __future__ import annotations

from typing import Any

# Standard Scoring Weights (Version 'v1.0.0')
DEFAULT_WEIGHTS: dict[str, float] = {
    "impact": 0.30,
    "commercial": 0.25,
    "urgency": 0.20,
    "relevance": 0.15,
    "effort": 0.15,
    "competition": 0.10,
}


def calculate_composite_score(
    effort: float,
    impact: float,
    urgency: float,
    commercial: float,
    competition: float,
    relevance: float,
    confidence: float,
    weights: dict[str, float] | None = None,
) -> tuple[float, dict[str, Any]]:
    """Deterministically calculate raw and composite opportunity score."""
    w = weights or DEFAULT_WEIGHTS

    raw_positive = (
        w["impact"] * impact
        + w["commercial"] * commercial
        + w["urgency"] * urgency
        + w["relevance"] * relevance
    )
    raw_friction = w["effort"] * effort + w["competition"] * competition
    net_raw = max(0.0, min(100.0, raw_positive - raw_friction))

    # Composite score scaled strictly by confidence factor (0.0 - 1.0)
    conf = max(0.0, min(1.0, confidence))
    composite = round(conf * net_raw, 2)

    breakdown: dict[str, Any] = {
        "effort": round(effort, 2),
        "impact": round(impact, 2),
        "urgency": round(urgency, 2),
        "commercial": round(commercial, 2),
        "competition": round(competition, 2),
        "relevance": round(relevance, 2),
        "confidence": round(conf, 4),
        "raw_positive": round(raw_positive, 2),
        "raw_friction": round(raw_friction, 2),
        "raw_score": round(net_raw, 2),
        "composite_score": composite,
        "formula": "confidence * max(0.0, (0.30*impact + 0.25*commercial + 0.20*urgency + 0.15*relevance) - (0.15*effort + 0.10*competition))",
        "weights": w,
    }
    return composite, breakdown


def evaluate_soundness_flags(
    evidence_count: int,
    effort: float,
    impact: float,
    urgency: float,
    confidence: float,
) -> list[str]:
    """Inspect dimensional parameters and emit explainable soundness flags."""
    flags: list[str] = []
    if evidence_count <= 1:
        flags.append("thin_evidence")
    if effort >= 70.0 and impact <= 40.0:
        flags.append("high_effort_low_impact")
    if confidence < 0.40:
        flags.append("uncalibrated_confidence")
    if urgency >= 80.0:
        flags.append("high_urgency_decay_risk")
    return flags
