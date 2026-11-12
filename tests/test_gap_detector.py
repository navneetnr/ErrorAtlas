"""
Unit tests for src.documentation.gap_detector.

Phase 5A coverage:
- Exact name matching
- Code-formatted matching (backticks)
- Contextual matching (near function name)
- Classification: documented / undocumented / uncertain
- Evidence collection
- Edge cases (empty corpus, missing names, generic words)
"""

import pytest

from src.documentation.gap_detector import (
    classify_exception,
    find_documentation_evidence,
    classify_all_exceptions,
)


# Helper: build a minimal aggregated exception record
def _agg(name, type_="raised", functions=None, files=None, occurrences=1):
    return {
        "exception_name": name,
        "type": type_,
        "occurrences": occurrences,
        "files": files or ["a.py"],
        "functions": functions or ["f"],
        "messages": [],
        "locations": [],
        "is_custom": type_ == "custom_class",
        "confidence": "high",
        "base_classes": [],
    }


# Helper: build a minimal corpus
def _corpus(docs=None, docstrings=None):
    return {
        "repo_root": "/fake",
        "documentation_files": docs or [],
        "docstrings": docstrings or [],
    }


def _doc(path, content, sections=None):
    return {
        "path": path,
        "type": "rst" if path.endswith(".rst") else "markdown",
        "content": content,
        "sections": sections or [],
    }


def _docstring(file, name, docstring, type_="class"):
    return {
        "file": file,
        "type": type_,
        "name": name,
        "docstring": docstring,
        "line": 1,
    }


# ---------------------------------------------------------------------------
# Exact match
# ---------------------------------------------------------------------------
def test_exact_match_documented():
    agg = _agg("ValueError", "raised", functions=["foo"])
    corpus = _corpus(docs=[
        _doc("docs/guide.rst", "When bad input is provided, ValueError is raised."),
    ])
    evidence = find_documentation_evidence(agg, corpus)
    assert len(evidence) >= 1
    assert evidence[0]["type"] == "exact_match"
    assert evidence[0]["location"] == "docs/guide.rst"


def test_exact_match_word_boundary():
    # "ValueError" should NOT match "ValueErrorExtra" (word boundary)
    agg = _agg("ValueError", "raised", functions=["foo"])
    corpus = _corpus(docs=[
        _doc("docs/guide.rst", "ValueErrorExtra is another thing."),
    ])
    evidence = find_documentation_evidence(agg, corpus)
    # No exact match for "ValueError" alone (it's part of longer word)
    exact_matches = [e for e in evidence if e["type"] == "exact_match"]
    assert len(exact_matches) == 0


def test_no_match_in_empty_corpus():
    agg = _agg("ValueError", "raised", functions=["foo"])
    corpus = _corpus()
    evidence = find_documentation_evidence(agg, corpus)
    assert evidence == []


# ---------------------------------------------------------------------------
# Code-formatted match
# ---------------------------------------------------------------------------
def test_code_formatted_match_in_docstring():
    agg = _agg("MyError", "custom_class", functions=[])
    corpus = _corpus(docstrings=[
        _docstring("src/m.py", "MyError", "The MyError class. Raised on failure."),
    ])
    evidence = find_documentation_evidence(agg, corpus)
    assert any(e["type"] == "docstring_match" for e in evidence)


# ---------------------------------------------------------------------------
# Contextual match (near function name)
# ---------------------------------------------------------------------------
def test_contextual_match_near_function():
    agg = _agg("ValueError", "raised", functions=["send"])
    # "send" and "ValueError" in same paragraph
    corpus = _corpus(docs=[
        _doc("docs/guide.rst",
             "The send method raises ValueError when the URL is invalid."),
    ])
    evidence = find_documentation_evidence(agg, corpus)
    contextual = [e for e in evidence if e["type"] == "contextual_match"]
    assert len(contextual) >= 1


def test_contextual_no_match_far_apart():
    agg = _agg("ValueError", "raised", functions=["send"])
    # "send" and "ValueError" far apart (>window)
    long_text = "The send method." + " " * 500 + "A ValueError elsewhere."
    corpus = _corpus(docs=[_doc("docs/guide.rst", long_text)])
    evidence = find_documentation_evidence(agg, corpus)
    contextual = [e for e in evidence if e["type"] == "contextual_match"]
    assert len(contextual) == 0


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------
def test_classify_documented():
    agg = _agg("ValueError", "raised", functions=["foo"])
    corpus = _corpus(docs=[
        _doc("docs/guide.rst", "The function foo raises ValueError on bad input."),
    ])
    result = classify_exception(agg, corpus)
    assert result["documentation_status"] == "documented"
    assert result["confidence"] in ("high", "medium")
    assert len(result["evidence"]) >= 1


def test_exception_name_only_is_partially_documented():
    agg = _agg("CustomError", "raised", functions=["special_operation"])
    result = classify_exception(agg, _corpus(docs=[_doc("README.md", "CustomError is an exception type.")]))
    assert result["documentation_status"] == "partially_documented"
    assert "without nearby function context" in result["reasoning"]


def test_classify_undocumented():
    agg = _agg("CustomError", "raised", functions=["foo"])
    corpus = _corpus(docs=[
        _doc("docs/guide.rst", "Nothing about exceptions here."),
    ])
    result = classify_exception(agg, corpus)
    assert result["documentation_status"] == "undocumented"
    assert result["evidence"] == []
    assert result["confidence"] == "low"
    assert "potential documentation gap" in result["reasoning"]


def test_classify_uncertain_docstring_only():
    # Found only in docstring, not in user-facing docs
    agg = _agg("CustomError", "custom_class", functions=[])
    corpus = _corpus(
        docs=[_doc("docs/guide.rst", "Some content.")],
        docstrings=[
            _docstring("src/m.py", "CustomError", "Raised on failure."),
        ],
    )
    result = classify_exception(agg, corpus)
    assert result["documentation_status"] == "uncertain"


def test_classify_handles_none_name():
    # bare except / bare raise
    agg = _agg(None, "bare_raise", functions=["foo"])
    corpus = _corpus()
    result = classify_exception(agg, corpus)
    assert result["documentation_status"] == "uncertain"
    assert result["confidence"] == "low"


# ---------------------------------------------------------------------------
# classify_all_exceptions
# ---------------------------------------------------------------------------
def test_classify_all_basic():
    aggs = [
        _agg("ValueError", "raised", functions=["foo"]),
        _agg("UnknownError", "raised", functions=["bar"]),
    ]
    corpus = _corpus(docs=[
        _doc("docs/guide.rst", "The foo function raises ValueError."),
    ])
    results = classify_all_exceptions(aggs, corpus)
    assert len(results) == 2
    by_name = {r["exception_name"]: r for r in results}
    assert by_name["ValueError"]["documentation_status"] == "documented"
    assert by_name["UnknownError"]["documentation_status"] == "undocumented"


def test_classify_all_empty():
    assert classify_all_exceptions([], _corpus()) == []
