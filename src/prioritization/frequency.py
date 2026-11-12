"""Occurrence-frequency baseline ranking."""
from __future__ import annotations


def rank_by_frequency(gaps: list[dict]) -> list[dict]:
    result = [dict(g) for g in gaps]
    result.sort(key=lambda g: (-int(g.get("occurrences", 0)), str(g.get("exception_name") or "")))
    for rank, gap in enumerate(result, 1):
        gap["frequency_rank"] = rank
    return result
