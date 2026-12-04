from src.prioritization.developer_demand import DemandWeights, rank_by_demand
from src.prioritization.frequency import rank_by_frequency
from src.prioritization.severity import rank_by_severity
from src.reporting.report_generator import to_csv_report, to_json_report, to_markdown_report


def test_demand_score_is_bounded_explainable_and_no_issues_means_no_demand():
    gaps = rank_by_demand([{"exception_name": "TimeoutError", "confidence": "high"}])
    assert gaps[0]["demand_score"] == 20.0  # confidence alone, no demand signal
    assert gaps[0]["score_breakdown"]["recurrence"] == 0
    assert gaps[0]["score_breakdown"]["recency"] == 0
    with __import__("pytest").raises(ValueError):
        DemandWeights(0, 0, 0, 0).normalized()


def test_three_rankers_keep_severity_distinct_from_frequency_and_demand():
    gaps = [
        {"exception_name": "ValueError", "occurrences": 4, "messages": ["invalid input"], "confidence": "high", "related_issues": []},
        {"exception_name": "RuntimeError", "occurrences": 1, "messages": ["critical data loss"], "confidence": "high", "related_issues": []},
    ]
    assert rank_by_frequency(gaps)[0]["exception_name"] == "ValueError"
    assert rank_by_severity(gaps)[0]["exception_name"] == "RuntimeError"
    assert all(g["demand_score"] == 20 for g in rank_by_demand(gaps))


def test_exports_include_gaps_and_explanation():
    result = {"repository": {"full_name": "org/repo"}, "python_files_analyzed": 1,
              "exceptions": [], "issues_fetched": 0,
              "gaps": [{"exception_name": "ValueError", "type": "raised", "occurrences": 1,
                        "documentation_status": "uncertain", "confidence": "low", "demand_score": 0,
                        "locations": [{"file": "src/a.py", "line": 4}], "reasoning": "Review candidate."}]}
    assert "ValueError" in to_csv_report(result["gaps"])
    assert '"full_name": "org/repo"' in to_json_report(result)
    markdown = to_markdown_report(result)
    assert "Review candidate." in markdown
    assert "src/a.py:4" in markdown


def test_markdown_report_supports_universal_analysis_schema():
    result = {
        "repository": {"name": "navneetnr/Bus-Passenger-Demand-Forecasting", "files_analyzed": 10},
        "files_analyzed": [f"src/module_{i}.py" for i in range(10)],
        "error_count": 2,
        "errors": [
            {"exception_name": "ValueError", "documentation_status": "documented", "locations": []},
            {"exception_name": "AssertionError", "documentation_status": "documented", "locations": []},
        ],
        "issues_fetched": None,
    }

    markdown = to_markdown_report(result)

    assert "# ErrorAtlas analysis: navneetnr/Bus-Passenger-Demand-Forecasting" in markdown
    assert "- Source files analyzed: 10" in markdown
    assert "- Error findings: 2" in markdown
    assert "- Potential documentation gaps: 0" in markdown
    assert "- Actual GitHub issues: unavailable" in markdown
    assert "### ValueError" in markdown
    assert "### AssertionError" in markdown
