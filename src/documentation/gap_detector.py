"""
Documentation gap detector (Phase 5A).

Classifies each exception aggregate into:
    - "documented"     : found in user-facing documentation
    - "undocumented"   : no mention found anywhere
    - "uncertain"      : only found in source docstrings, or name is None

Every classification is accompanied by:
    - evidence[]       : list of matches (location + snippet + type)
    - reasoning        : human-readable explanation
    - confidence       : high | medium | low

Matching strategies:
    1. exact_match       : word-boundary name match in user-facing docs
    2. docstring_match   : word-boundary name match in source docstrings
    3. contextual_match  : exception name AND function name within ~250 chars
                           in user-facing docs (strong signal of behavior docs)

Known limitations (Phase 5A):
    - No message-based matching yet
    - Section attribution is not implemented (section is always None)
    - Case-sensitive matching (Phase 5B may add case-insensitive)
    - No fuzzy/partial name matching
"""

import re
from typing import Optional


_CONTEXTUAL_WINDOW = 250  # chars
_SNIPPET_BEFORE = 100
_SNIPPET_AFTER = 150


def _name_regex(name: str) -> "re.Pattern[str]":
    """Word-boundary, case-sensitive regex for an exception name."""
    return re.compile(r"\b" + re.escape(name) + r"\b")


def _make_snippet(text: str, pos: int, name_len: int) -> str:
    """Extract a readable snippet around a match."""
    start = max(0, pos - _SNIPPET_BEFORE)
    end = min(len(text), pos + name_len + _SNIPPET_AFTER)
    return text[start:end].replace("\n", " ").strip()


def _search_in_doc_entry(
    agg: dict,
    doc_entry: dict,
    evidence: list[dict],
) -> None:
    """
    Search one documentation file entry for the exception.
    Appends evidence entries for matches found.
    """
    name = agg["exception_name"]
    content = doc_entry.get("content", "")
    location = doc_entry.get("path", "<unknown>")
    regex = _name_regex(name)

    # --- exact match ---
    for m in regex.finditer(content):
        evidence.append({
            "type": "exact_match",
            "location": location,
            "section": None,
            "snippet": _make_snippet(content, m.start(), len(name)),
        })

    # --- contextual match (only if we have functions to correlate) ---
    functions = agg.get("functions", [])
    if functions:
        for m in regex.finditer(content):
            exc_pos = m.start()
            for fn in functions:
                fn_regex = re.compile(r"\b" + re.escape(fn) + r"\b")
                for fm in fn_regex.finditer(content):
                    if abs(fm.start() - exc_pos) <= _CONTEXTUAL_WINDOW:
                        evidence.append({
                            "type": "contextual_match",
                            "location": location,
                            "section": None,
                            "snippet": _make_snippet(content, min(fm.start(), exc_pos), len(name)),
                        })
                        # one contextual hit per (exc, fn) pair is enough
                        break
                else:
                    continue
                break  # stop after first contextual hit for this exc occurrence


def _search_in_docstring(
    agg: dict,
    ds_entry: dict,
    evidence: list[dict],
) -> None:
    """Search a docstring entry for the exception name."""
    name = agg["exception_name"]
    text = ds_entry.get("docstring", "")
    location = ds_entry.get("file", "<unknown>")

    # --- metadata match: this docstring belongs to the exception class/function ---
    if ds_entry.get("name") == name:
        evidence.append({
            "type": "metadata_match",
            "location": location,
            "section": None,
            "snippet": (text[:150].replace("\n", " ").strip()
                        if text else f"<docstring for {name}>"),
        })

    # --- text match: exception name mentioned inside docstring body ---
    regex = _name_regex(name)
    for m in regex.finditer(text):
        evidence.append({
            "type": "docstring_match",
            "location": location,
            "section": None,
            "snippet": _make_snippet(text, m.start(), len(name)),
        })


def find_documentation_evidence(agg: dict, corpus: dict) -> list[dict]:
    """
    Find all documentation evidence for one aggregated exception.

    Returns a (possibly empty) list of evidence dicts.
    """
    evidence: list[dict] = []
    name = agg.get("exception_name")

    # Nothing to search for bare raise / bare except
    if not name:
        return evidence

    for doc_entry in corpus.get("documentation_files", []):
        _search_in_doc_entry(agg, doc_entry, evidence)

    for ds_entry in corpus.get("docstrings", []):
        _search_in_docstring(agg, ds_entry, evidence)

    return evidence


def _has_user_doc_evidence(evidence: list[dict]) -> bool:
    return any(
        e["type"] in ("exact_match", "contextual_match")
        for e in evidence
    )


def _has_only_docstring_evidence(evidence: list[dict]) -> bool:
    return (
        bool(evidence)
        and all(e["type"] in ("docstring_match", "metadata_match") for e in evidence)
    )


def classify_exception(agg: dict, corpus: dict) -> dict:
    """
    Classify one exception aggregate against the documentation corpus.

    Returns dict with keys:
        exception_name, type, occurrences, files, functions,
        documentation_status, confidence, evidence, reasoning
    """
    name = agg.get("exception_name")
    evidence = find_documentation_evidence(agg, corpus)

    # Base fields carried through
    result = {
        "exception_name": name,
        "type": agg.get("type"),
        "occurrences": agg.get("occurrences", 0),
        "files": agg.get("files", []),
        "functions": agg.get("functions", []),
        "locations": agg.get("locations", []),
        "messages": agg.get("messages", []),
        "source_evidence": agg.get("source_evidence", []),
        "evidence": evidence,
    }

    # --- Classification decisions ---
    if not name:
        # bare raise / bare except — cannot search, always uncertain
        result["documentation_status"] = "uncertain"
        result["confidence"] = "low"
        result["reasoning"] = (
            "Exception name is unavailable (bare raise or bare except); "
            "manual review required."
        )
        return result

    if _has_user_doc_evidence(evidence):
        # An exception-name mention alone is weaker than behavior/function context.
        has_context = any(e["type"] == "contextual_match" for e in evidence)
        has_exact = any(e["type"] == "exact_match" for e in evidence)
        result["documentation_status"] = "documented" if has_context else "partially_documented"
        result["confidence"] = "high" if has_exact else "medium"
        locations = sorted({e["location"] for e in evidence if e["type"] != "docstring_match"})
        match_description = (
            f"Behavior/context match found in {len(locations)} user-facing document(s): "
            if has_context else
            f"Exception name mentioned without nearby function context in {len(locations)} user-facing document(s): "
        )
        result["reasoning"] = (
            match_description + f"{', '.join(locations[:3])}"
            + f"{'...' if len(locations) > 3 else ''}."
        )
        return result

    if _has_only_docstring_evidence(evidence):
        # Only self-documented in code; user docs missing
        result["documentation_status"] = "uncertain"
        result["confidence"] = "medium"
        locations = sorted({e["location"] for e in evidence})
        result["reasoning"] = (
            f"Found only in source docstrings (not user docs): "
            f"{', '.join(locations[:3])}"
            f"{'...' if len(locations) > 3 else ''}. "
            "Manual review recommended."
        )
        return result

    # No evidence at all — clear gap
    result["documentation_status"] = "undocumented"
    result["confidence"] = "low"
    result["reasoning"] = (
        "No textual match was found in the scanned documentation or docstrings. "
        "This is a potential documentation gap and requires manual review."
    )
    return result


def classify_all_exceptions(aggregates: list[dict], corpus: dict) -> list[dict]:
    """Apply classify_exception to every aggregate; return list of results."""
    if not aggregates:
        return []
    return [classify_exception(agg, corpus) for agg in aggregates]
