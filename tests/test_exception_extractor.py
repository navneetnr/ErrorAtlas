"""
Unit tests for src.analyzer.exception_extractor.

Tests pure aggregation logic: raw records in -> deduplicated aggregates out.
"""

import pytest

from src.analyzer.exception_extractor import (
    aggregate_exceptions,
    aggregate_file_results,
)


def test_empty_input():
    assert aggregate_exceptions([]) == []


def test_single_raised():
    records = [{
        "type": "raised", "exception_name": "ValueError", "message": "bad",
        "line": 10, "col": 0, "function": "foo", "extraction_type": "call",
        "file": "a.py",
    }]
    out = aggregate_exceptions(records)
    assert len(out) == 1
    a = out[0]
    assert a["exception_name"] == "ValueError"
    assert a["type"] == "raised"
    assert a["occurrences"] == 1
    assert a["is_custom"] is False
    assert a["confidence"] == "high"
    assert a["files"] == ["a.py"]
    assert a["functions"] == ["foo"]
    assert a["messages"] == ["bad"]


def test_two_raised_value_errors_aggregate():
    records = [
        {"type": "raised", "exception_name": "ValueError", "message": None,
         "line": 10, "col": 0, "function": "foo", "extraction_type": "direct_name",
         "file": "a.py"},
        {"type": "raised", "exception_name": "ValueError", "message": None,
         "line": 20, "col": 0, "function": "bar", "extraction_type": "direct_name",
         "file": "b.py"},
    ]
    out = aggregate_exceptions(records)
    assert len(out) == 1
    a = out[0]
    assert a["occurrences"] == 2
    assert sorted(a["files"]) == ["a.py", "b.py"]
    assert sorted(a["functions"]) == ["bar", "foo"]
    assert len(a["locations"]) == 2


def test_raised_and_caught_separate():
    records = [
        {"type": "raised", "exception_name": "ValueError", "message": None,
         "line": 10, "col": 0, "function": "foo", "extraction_type": "direct_name",
         "file": "a.py"},
        {"type": "caught", "exception_name": "ValueError", "message": None,
         "line": 15, "col": 0, "function": "foo", "extraction_type": "except_handler",
         "file": "a.py"},
    ]
    out = aggregate_exceptions(records)
    assert len(out) == 2
    types = sorted(a["type"] for a in out)
    assert types == ["caught", "raised"]


def test_custom_class_flagged():
    records = [{
        "type": "custom_class", "exception_name": "MyError", "message": None,
        "line": 5, "col": 0, "function": None, "extraction_type": "class_definition",
        "base_classes": ["Exception"], "file": "a.py",
    }]
    out = aggregate_exceptions(records)
    assert len(out) == 1
    assert out[0]["is_custom"] is True
    assert out[0]["base_classes"] == ["Exception"]


def test_confidence_aggregation_picks_best():
    # 1 direct_name (high) + 1 attribute (medium) -> overall high
    records = [
        {"type": "raised", "exception_name": "InvalidURL", "message": None,
         "line": 1, "col": 0, "function": "f", "extraction_type": "direct_name",
         "file": "a.py"},
        {"type": "raised", "exception_name": "InvalidURL", "message": None,
         "line": 2, "col": 0, "function": "f", "extraction_type": "attribute",
         "file": "a.py"},
    ]
    out = aggregate_exceptions(records)
    assert out[0]["confidence"] == "high"


def test_messages_deduplicated():
    records = [
        {"type": "raised", "exception_name": "ValueError", "message": "same",
         "line": 1, "col": 0, "function": "f", "extraction_type": "call",
         "file": "a.py"},
        {"type": "raised", "exception_name": "ValueError", "message": "same",
         "line": 2, "col": 0, "function": "f", "extraction_type": "call",
         "file": "a.py"},
        {"type": "raised", "exception_name": "ValueError", "message": "other",
         "line": 3, "col": 0, "function": "f", "extraction_type": "call",
         "file": "a.py"},
    ]
    out = aggregate_exceptions(records)
    assert sorted(out[0]["messages"]) == ["other", "same"]


def test_aggregate_file_results():
    # Simulate two file analyze_file_for_raises() outputs
    file_results = [
        {"file": "a.py", "status": "ok", "raises": [
            {"type": "raised", "exception_name": "ValueError", "message": None,
             "line": 1, "col": 0, "function": "f", "extraction_type": "direct_name"},
        ]},
        {"file": "b.py", "status": "ok", "raises": [
            {"type": "raised", "exception_name": "ValueError", "message": None,
             "line": 5, "col": 0, "function": "g", "extraction_type": "direct_name"},
        ]},
    ]
    out = aggregate_file_results(file_results)
    assert len(out) == 1
    assert out[0]["occurrences"] == 2
    assert sorted(out[0]["files"]) == ["a.py", "b.py"]


def test_aggregate_file_results_skips_errors():
    file_results = [
        {"file": "a.py", "status": "syntax_error", "error": "..."},
        {"file": "b.py", "status": "ok", "raises": []},
    ]
    out = aggregate_file_results(file_results)
    assert out == []


def test_locations_preserved():
    records = [
        {"type": "raised", "exception_name": "KeyError", "message": None,
         "line": 10, "col": 4, "function": "f", "extraction_type": "direct_name",
         "file": "x.py"},
        {"type": "raised", "exception_name": "KeyError", "message": None,
         "line": 25, "col": 8, "function": "g", "extraction_type": "direct_name",
         "file": "x.py"},
    ]
    out = aggregate_exceptions(records)
    locs = out[0]["locations"]
    assert len(locs) == 2
    lines = sorted(l["line"] for l in locs)
    assert lines == [10, 25]


def test_bare_except_low_confidence():
    records = [{
        "type": "caught", "exception_name": None, "message": None,
        "line": 1, "col": 0, "function": "f", "extraction_type": "bare_except",
        "file": "a.py",
    }]
    out = aggregate_exceptions(records)
    assert len(out) == 1
    assert out[0]["confidence"] == "low"
    assert out[0]["exception_name"] is None
