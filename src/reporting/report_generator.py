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
    gaps = analysis.get("gaps", [])
    lines = [f"# ErrorAtlas analysis: {repo.get('full_name', 'repository')}", "",
             f"Generated: {datetime.now(timezone.utc).isoformat()}", "",
             f"- Python files analyzed: {analysis.get('python_files_analyzed', 0)}",
             f"- Exception aggregates: {len(analysis.get('exceptions', []))}",
             f"- Potential gaps: {sum(g.get('documentation_status') != 'documented' for g in gaps)}",
             f"- Issues fetched: {analysis.get('issues_fetched', 0)}", "",
             "## Ranked potential documentation gaps", ""]
    for gap in gaps:
        source_refs = ", ".join(
            "{}:{}".format(item.get("file", "?"), item.get("line", "?"))
            for item in gap.get("locations", [])
        )
        lines += [f"### {gap.get('exception_name') or 'Unknown exception'} — {gap.get('demand_score', 0)}/100",
                  f"Status: {gap.get('documentation_status')} ({gap.get('confidence')} confidence)",
                  f"Reason: {gap.get('reasoning', 'No explanation supplied.')}",
                  f"Source: {source_refs or 'not available'}"]
        lines.append("Related issues: " + (", ".join(f"[#{i.get('number')}]({i.get('url')})" for i in gap.get("related_issues", [])) or "none found"))
        lines.append("Score factors: " + json.dumps(gap.get("score_breakdown", {}), sort_keys=True))
        lines.append("")
    lines += ["## Limitations", "", "Issue relevance is a lexical signal, not proof of causation or severity. "
              "Absence of a documentation match is a potential gap that needs human review. "
              "Severity baseline uses explicit words in extracted exception messages/evidence only.", ""]
    return "\n".join(lines)
