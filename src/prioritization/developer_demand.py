"""Explainable demand-weighted scoring, with configurable factor weights."""
from __future__ import annotations

from dataclasses import dataclass
from math import log1p


@dataclass(frozen=True)
class DemandWeights:
    recurrence: float = 0.30
    recency: float = 0.20
    relevance: float = 0.30
    gap_confidence: float = 0.20

    def normalized(self) -> dict[str, float]:
        values = {"recurrence": self.recurrence, "recency": self.recency,
                  "relevance": self.relevance, "gap_confidence": self.gap_confidence}
        if any(v < 0 for v in values.values()) or sum(values.values()) <= 0:
            raise ValueError("Scoring weights must be non-negative with a positive total.")
        total = sum(values.values())
        return {k: v / total for k, v in values.items()}


def score_demand(gap: dict, weights: DemandWeights | None = None) -> dict:
    weights = weights or DemandWeights()
    w = weights.normalized()
    issues = gap.get("related_issues", [])
    count = len(issues)
    recurrence = min(1.0, log1p(count) / log1p(10)) if count else 0.0
    relevance = sum(float(i.get("relevance", 0)) for i in issues) / count if count else 0.0
    ages = [i.get("age_days") for i in issues if isinstance(i.get("age_days"), (int, float))]
    recency = sum(2 ** (-float(age) / 180) for age in ages) / len(ages) if ages else 0.0
    confidence = {"high": 1.0, "medium": 0.65, "low": 0.3}.get(str(gap.get("confidence", "low")).lower(), 0.3)
    factors = {"recurrence": recurrence, "recency": recency,
               "relevance": relevance, "gap_confidence": confidence}
    breakdown = {key: round(100 * w[key] * factors[key], 2) for key in factors}
    return {"demand_score": round(sum(breakdown.values()), 2), "score_breakdown": breakdown,
            "score_factors": {k: round(v, 3) for k, v in factors.items()},
            "scoring_weights": {k: round(v, 3) for k, v in w.items()}}


def rank_by_demand(gaps: list[dict], weights: DemandWeights | None = None) -> list[dict]:
    result = [{**g, **score_demand(g, weights)} for g in gaps]
    result.sort(key=lambda g: (-g["demand_score"], str(g.get("exception_name") or "")))
    for rank, gap in enumerate(result, 1):
        gap["demand_rank"] = rank
    return result
