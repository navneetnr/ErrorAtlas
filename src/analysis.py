"""Orchestrate repository analysis without importing or executing its code."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from src.analyzer.ast_analyzer import analyze_file_for_raises
from src.analyzer.exception_extractor import aggregate_file_results
from src.documentation.doc_parser import build_documentation_corpus
from src.documentation.gap_detector import classify_all_exceptions
from src.github.api_client import GitHubAPIError, fetch_repository_metadata
from src.github.issues import fetch_repository_issues_with_stats, match_issues_to_gap
from src.github.repo_clone import collect_python_files, prepare_repository
from src.github.repository import parse_repository_url
from src.prioritization.developer_demand import rank_by_demand
from src.prioritization.developer_demand import DemandWeights
from src.prioritization.frequency import rank_by_frequency
from src.prioritization.severity import rank_by_severity

logger = logging.getLogger(__name__)
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_REPOSITORY_SIZE_KB = 512_000
METHODOLOGY_VERSION = "0.2.0"


def analyze_repository(url: str, data_dir: Path = Path("data/repositories"),
                       max_files: int = 2500, max_issues: int = 500,
                       progress=None, weights: DemandWeights | None = None) -> dict:
    parsed = parse_repository_url(url)
    owner, repo = parsed["owner"], parsed["repo"]
    tick = progress or (lambda _label: None)
    tick("Fetching repository metadata")
    metadata = fetch_repository_metadata(owner, repo)
    if metadata.get("size_kb", 0) > MAX_REPOSITORY_SIZE_KB:
        raise GitHubAPIError(
            f"Repository reports {metadata['size_kb']:,} KB, above the "
            f"{MAX_REPOSITORY_SIZE_KB:,} KB analysis limit."
        )
    tick("Fetching repository source")
    checkout = prepare_repository(
        owner, repo, parsed["clone_url"], data_dir, metadata.get("default_branch")
    )
    root = checkout["path"]
    tracked_files = checkout.get("tracked_files")
    files = collect_python_files(root, max_files=max_files, tracked_files=tracked_files)
    file_results = []
    for path in files:
        try:
            if path.stat().st_size > MAX_SOURCE_BYTES:
                logger.warning("Skipping oversized source file %s", path.name)
                continue
        except OSError:
            continue
        result = analyze_file_for_raises(path)
        if result.get("status") == "ok":
            try:
                source_lines = path.read_text(encoding="utf-8-sig").splitlines()
                rel = path.relative_to(root).as_posix()
                result["file"] = rel
                for record in result.get("raises", []):
                    line = record.get("line", 0)
                    record["source_evidence"] = source_lines[line - 1].strip()[:500] if 0 < line <= len(source_lines) else ""
            except (OSError, UnicodeError, ValueError):
                pass
        file_results.append(result)
    exceptions = aggregate_file_results(file_results)
    tick("Analyzing documentation")
    corpus = build_documentation_corpus(root, tracked_files=tracked_files)
    gaps = classify_all_exceptions(exceptions, corpus)
    tick("Fetching GitHub issues")
    warnings = []
    try:
        issues, issue_stats = fetch_repository_issues_with_stats(owner, repo, max_issues=max_issues)
    except GitHubAPIError as exc:
        logger.warning("Issue analysis unavailable: %s", exc)
        issues = []
        issue_stats = {"owner": owner, "repository": repo, "endpoint": f"https://api.github.com/repos/{owner}/{repo}/issues",
                       "status": "error", "reason": str(exc), "total_api_records": None,
                       "actual_issues": None, "pull_requests_excluded": None, "duplicates_removed": None,
                       "duplicate_issues": None, "failed_requests": 1, "pages_fetched": None,
                       "rate_limit_remaining": None}
        warnings.append(f"GitHub issues could not be fetched: {exc}")
    for gap in gaps:
        gap["related_issues"] = match_issues_to_gap(gap, issues)
        source_locations = gap.get("locations", [])
        first_location = source_locations[0] if source_locations else {}
        gap["documentation_improvement_suggestion"] = (
            f"Document the conditions that lead to {gap.get('exception_name') or 'this error'} and the expected handling. "
            f"Review source evidence at {first_location.get('file', 'unknown')}:{first_location.get('line', '?')}."
        )
    relevant_by_id = {}
    for gap in gaps:
        for issue in gap["related_issues"]:
            relevant_by_id[str(issue.get("id") or issue.get("url") or issue.get("number"))] = issue
    relevant_issues = list(relevant_by_id.values())
    issue_stats["relevant_issues"] = len(relevant_issues)
    issue_stats["unrelated_issues_filtered"] = max(0, len(issues) - len(relevant_issues)) if issue_stats["status"] == "ok" else None
    issue_stats["issues_fetched"] = len(issues) if issue_stats["status"] == "ok" else None
    issue_stats["unique_actual_issues"] = len(issues) if issue_stats["status"] == "ok" else None
    potential = [g for g in gaps if g.get("documentation_status") != "documented"]
    demand = rank_by_demand(potential, weights)
    for gap in demand:
        gap["demand_evidence_status"] = "supported_by_relevant_issues" if gap.get("related_issues") else "insufficient_github_issue_evidence"
        gap["demand_explanation"] = ("Developer-demand score uses relevant issue matches." if gap.get("related_issues")
                                     else "Insufficient GitHub issue evidence for developer-demand scoring.")
    freq = {g.get("exception_name"): g for g in rank_by_frequency(potential)}
    severity = {g.get("exception_name"): g for g in rank_by_severity(potential)}
    for gap in demand:
        name = gap.get("exception_name")
        gap["frequency_rank"] = freq.get(name, {}).get("frequency_rank")
        gap["severity_rank"] = severity.get(name, {}).get("severity_rank")
        gap["severity_score"] = severity.get(name, {}).get("severity_score", 0)
        gap["severity_evidence"] = severity.get(name, {}).get("severity_evidence", [])
    tick("Analysis complete")
    all_gaps = sorted(gaps, key=lambda g: (g.get("documentation_status") != "documented", -g.get("occurrences", 0)))
    normalized_url = parsed["normalized_url"]
    scoring_weights = (weights or DemandWeights()).normalized()
    provenance = {
        "input_url": url.strip(), "repository_url": normalized_url,
        "owner": owner, "repository": repo,
        "branch": checkout["branch"], "commit_sha": checkout["commit_sha"],
        "analyzed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "cache_status": checkout["cache_status"],
        "methodology_version": METHODOLOGY_VERSION,
        "configuration": {
            "max_python_files": max_files, "max_issues": max_issues,
            "max_source_file_bytes": MAX_SOURCE_BYTES,
            "max_repository_size_kb": MAX_REPOSITORY_SIZE_KB,
            "demand_weights": scoring_weights,
        },
    }
    return {"repository": metadata, "python_files_analyzed": len(file_results),
            "exceptions": exceptions, "gaps": all_gaps, "potential_gaps": demand,
            "issues_fetched": issue_stats["issues_fetched"], "all_fetched_issues": issues,
            "relevant_issues": relevant_issues, "github_issue_stats": issue_stats, "warnings": warnings,
            "provenance": provenance,
            "analysis_limits": {"max_python_files": max_files, "max_source_file_bytes": MAX_SOURCE_BYTES,
                                "max_repository_size_kb": MAX_REPOSITORY_SIZE_KB,
                                "max_issues": max_issues}}
