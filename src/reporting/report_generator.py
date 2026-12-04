"""Evidence-preserving JSON, CSV and Markdown report exports."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone


def _json_default(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def to_json_report(analysis: dict) -> str:
    return json.dumps(analysis, indent=2, ensure_ascii=False, default=_json_default)


def to_csv_report(gaps: list[dict]) -> str:
    fields = ["exception_name", "type", "documentation_status", "confidence", "occurrences",
              "demand_score", "frequency_rank", "severity_rank", "files", "functions", "reasoning"]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for gap in gaps:
        writer.writerow({**gap,
            "files": "; ".join(gap.get("files", [])),
            "functions": "; ".join(gap.get("functions", [])),
        })
    return stream.getvalue()


def to_markdown_report(analysis: dict) -> str:
    repo = analysis.get("repository", {})
    gaps = analysis.get("gaps") or analysis.get("errors", [])
    repository_name = repo.get("full_name") or repo.get("name") or "repository"
    files_analyzed = analysis.get("python_files_analyzed")
    if files_analyzed is None:
        files_analyzed = len(analysis.get("files_analyzed", []))
        if not files_analyzed:
            files_analyzed = repo.get("files_analyzed", 0)
    error_count = analysis.get("error_count")
    if error_count is None:
        error_count = len(analysis.get("exceptions", [])) or len(gaps)
    potential_gap_count = sum(g.get("documentation_status") != "documented" for g in gaps)
    issues_fetched = analysis.get("issues_fetched")
    if issues_fetched is None:
        issues_fetched = "unavailable"
    lines = [f"# ErrorAtlas analysis: {repository_name}", "",
             f"Generated: {datetime.now(timezone.utc).isoformat()}", "",
             f"- Source files analyzed: {files_analyzed}",
             f"- Error findings: {error_count}",
             f"- Potential documentation gaps: {potential_gap_count}",
              f"- Actual GitHub issues: {issues_fetched}", "",
             "## Ranked error findings", ""]
    issue_stats = analysis.get("github_issue_stats", {})
    if issue_stats:
        lines += ["## GitHub issue fetching", "",
                  f"- API records: {issue_stats.get('total_api_records', 'unavailable')}",
                  f"- Actual issues before deduplication: {issue_stats.get('actual_issues', 'unavailable')}",
                  f"- Relevant issues: {issue_stats.get('relevant_issues', 'unavailable')}",
                  f"- Duplicates removed: {issue_stats.get('duplicates_removed', 'unavailable')}",
                  f"- Unrelated issues filtered: {issue_stats.get('unrelated_issues_filtered', 'unavailable')}",
                  f"- Fetch status: {issue_stats.get('status', 'unknown')}",
                  f"- Explanation: {issue_stats.get('reason') or 'No additional explanation.'}", ""]
    for gap in gaps:
        source_refs = ", ".join(
            "{}:{}".format(item.get("file", "?"), item.get("line", "?"))
            for item in gap.get("locations", [])
        )
        lines += [f"### {gap.get('exception_name') or 'Unknown exception'} — {gap.get('demand_score', 0)}/100",
                  f"Status: {gap.get('documentation_status')} ({gap.get('confidence')} confidence)",
                  f"Reason: {gap.get('reasoning', 'No explanation supplied.')}",
                  f"Source: {source_refs or 'not available'}"]
        if gap.get("documentation_status") == "undocumented":
            lines.append("Suggested documentation improvement: " + gap.get("documentation_improvement_suggestion", "Describe failure conditions and expected handling based on the source evidence."))
        lines.append(gap.get("demand_explanation", "Insufficient GitHub issue evidence for developer-demand scoring."))
        lines.append("Related issues: " + (", ".join(f"[#{i.get('number')}]({i.get('url')})" for i in gap.get("related_issues", [])) or "none found"))
        lines.append("Score factors: " + json.dumps(gap.get("score_breakdown", {}), sort_keys=True))
        lines.append("")
    lines += ["## Limitations", "", "Issue relevance is a lexical signal, not proof of causation or severity. "
              "Absence of a documentation match is a potential gap that needs human review. "
              "Severity baseline uses explicit words in extracted exception messages/evidence only.", ""]
    return "\n".join(lines)
