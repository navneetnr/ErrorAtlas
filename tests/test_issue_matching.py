from datetime import datetime, timezone

from src.github.issues import match_issues_to_gap


def test_matches_by_exception_or_context_and_preserves_evidence():
    gap = {"exception_name": "CacheError", "functions": ["load_cache"], "messages": ["cache expired"]}
    issues = [
        {"number": 3, "title": "CacheError while loading", "body": "", "url": "https://github.com/a/b/issues/3",
         "updated_at": "2026-11-01T00:00:00Z"},
        {"number": 4, "title": "Unrelated styling", "body": "colors and fonts", "url": "https://github.com/a/b/issues/4"},
    ]
    found = match_issues_to_gap(gap, issues, now=datetime(2026, 11, 12, tzinfo=timezone.utc))
    assert [x["number"] for x in found] == [3]
    assert found[0]["relevance"] == 1
    assert "cacheerror" in found[0]["matched_terms"]
