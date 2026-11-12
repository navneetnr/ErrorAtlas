"""
Exception extraction and aggregation.

Transforms raw per-raise records from ast_analyzer into deduplicated,
aggregated exception facts suitable for gap detection and prioritization.

Aggregation key: (exception_name, type)
Where type is one of: raised | caught | custom_class | bare_raise

Design:
- Preserves all locations for traceability (auditable evidence)
- Deduplicates files/functions/messages via sets
- Adds a 'confidence' field aggregated across all occurrences
- Never guesses exception types; None names are preserved (bare except/raise)

NOT handled here (by design):
- Cross-file import resolution (would require execution)
- F-string message evaluation
- Inheritance hierarchy beyond same-file base class detection
"""

from collections import defaultdict


# Confidence per extraction_type. Higher = more reliable signal.
_CONFIDENCE_MAP = {
    "direct_name": "high",
    "call": "high",
    "except_handler": "high",
    "tuple_except": "high",
    "class_definition": "high",
    "attribute": "medium",
    "bare_except": "low",
    "bare_raise": "low",
    "dynamic": "low",
    "unknown": "low",
}

# Priority for picking "best" confidence across occurrences.
_CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


def _best_confidence(extraction_types: list[str]) -> str:
    """Return the highest-confidence label among extraction types."""
    best = "low"
    for et in extraction_types:
        conf = _CONFIDENCE_MAP.get(et, "low")
        if _CONFIDENCE_RANK[conf] > _CONFIDENCE_RANK[best]:
            best = conf
    return best


def _aggregate_group(key: tuple, group: list[dict]) -> dict:
    """
    Aggregate one (exception_name, type) group into a single record.

    Args:
        key: (exception_name, type) tuple
        group: list of raw records with this key

    Returns:
        Aggregated dict.
    """
    exception_name, exc_type = key

    files = sorted({r["file"] for r in group if r.get("file")})
    functions = sorted({
        r["function"] for r in group
        if r.get("function")  # skip None
    })
    messages = sorted({
        r["message"] for r in group
        if r.get("message")  # skip None
    })
    source_evidence = sorted({r["source_evidence"] for r in group if r.get("source_evidence")})
    locations = [
        {
            "file": r.get("file"),
            "line": r.get("line"),
            "column": r.get("col"),
            "function": r.get("function"),
            "source_evidence": r.get("source_evidence", ""),
        }
        for r in group
    ]
    extraction_types = [r.get("extraction_type", "unknown") for r in group]
    confidence = _best_confidence(extraction_types)

    is_custom = exc_type == "custom_class"
    # base_classes only meaningful for custom classes
    base_classes = []
    if is_custom:
        for r in group:
            if r.get("base_classes"):
                base_classes = r["base_classes"]
                break

    return {
        "exception_name": exception_name,
        "type": exc_type,
        "occurrences": len(group),
        "is_custom": is_custom,
        "confidence": confidence,
        "files": files,
        "functions": functions,
        "messages": messages,
        "source_evidence": source_evidence,
        "locations": locations,
        "base_classes": base_classes,
    }


def _sort_key(agg: dict) -> tuple:
    """
    Sort aggregates deterministically:
      1. Higher occurrences first
      2. Name ascending (None last) as tie-breaker
      3. Type as final tie-breaker
    """
    name = agg["exception_name"]
    # Push None names to the end
    name_key = (1, "") if name is None else (0, name.lower())
    return (-agg["occurrences"], name_key, agg["type"])


def aggregate_exceptions(records: list[dict]) -> list[dict]:
    """
    Aggregate raw exception records into deduplicated summary entries.

    Each raw record must have at minimum:
        - type (raised | caught | custom_class | bare_raise)
        - exception_name (str or None)
        - extraction_type (str)
    and ideally:
        - file, line, function, message, base_classes

    Returns list of aggregated dicts sorted by occurrences desc.
    """
    if not records:
        return []

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        key = (r.get("exception_name"), r.get("type"))
        groups[key].append(r)

    aggregates = [_aggregate_group(k, v) for k, v in groups.items()]
    aggregates.sort(key=_sort_key)
    return aggregates


def aggregate_file_results(file_results: list[dict]) -> list[dict]:
    """
    Convenience wrapper: takes a list of analyze_file_for_raises() results
    and produces aggregated exceptions across all files.

    Skips files whose status != "ok".

    Injects the file path into each raw record (which ast_analyzer does not
    put there for compactness) before aggregating.
    """
    flat_records: list[dict] = []
    for fr in file_results:
        if fr.get("status") != "ok":
            continue
        file_path = fr.get("file")
        for rec in fr.get("raises", []):
            enriched = dict(rec)
            enriched["file"] = file_path
            flat_records.append(enriched)

    return aggregate_exceptions(flat_records)
