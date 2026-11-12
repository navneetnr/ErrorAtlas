"""Conservative severity baseline using explicit severity words only."""
from __future__ import annotations

SEVERITY_TERMS = {"critical": 1.0, "security": 1.0, "data loss": 0.9, "corrupt": 0.9,
                   "fatal": 0.8, "unrecoverable": 0.8, "timeout": 0.5, "warning": 0.2}


def score_severity(gap: dict) -> tuple[float, list[str]]:
    evidence = " ".join(str(x) for x in gap.get("messages", []))
    evidence += " " + " ".join(str(x) for x in gap.get("source_evidence", []))
    lowered = evidence.lower()
    matched = [term for term in SEVERITY_TERMS if term in lowered]
    return (max((SEVERITY_TERMS[t] for t in matched), default=0.0), matched)


def rank_by_severity(gaps: list[dict]) -> list[dict]:
    result = [dict(g) for g in gaps]
    for gap in result:
        gap["severity_score"], gap["severity_evidence"] = score_severity(gap)
    result.sort(key=lambda g: (-g["severity_score"], str(g.get("exception_name") or "")))
    for rank, gap in enumerate(result, 1):
        gap["severity_rank"] = rank
    return result
