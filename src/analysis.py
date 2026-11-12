"""Orchestrate repository analysis without importing or executing its code."""
from __future__ import annotations

import logging
from pathlib import Path

from src.analyzer.ast_analyzer import analyze_file_for_raises
from src.analyzer.exception_extractor import aggregate_file_results
from src.documentation.doc_parser import build_documentation_corpus
from src.documentation.gap_detector import classify_all_exceptions
from src.github.api_client import GitHubAPIError, fetch_repository_metadata
from src.github.issues import fetch_repository_issues, match_issues_to_gap
from src.github.repo_clone import clone_repository, collect_python_files
from src.github.repository import parse_repository_url
from src.prioritization.developer_demand import rank_by_demand
from src.prioritization.developer_demand import DemandWeights
from src.prioritization.frequency import rank_by_frequency
from src.prioritization.severity import rank_by_severity

logger = logging.getLogger(__name__)
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_REPOSITORY_SIZE_KB = 512_000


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
    root = clone_repository(owner, repo, parsed["clone_url"], data_dir)
    files = collect_python_files(root, max_files=max_files)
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
                for record in result.get("raises", []):
                    line = record.get("line", 0)
                    record["file"] = rel
                    record["source_evidence"] = source_lines[line - 1].strip()[:500] if 0 < line <= len(source_lines) else ""
            except (OSError, UnicodeError, ValueError):
                pass
        file_results.append(result)
    exceptions = aggregate_file_results(file_results)
    tick("Analyzing documentation")
    corpus = build_documentation_corpus(root)
    gaps = classify_all_exceptions(exceptions, corpus)
    tick("Fetching GitHub issues")
    warnings = []
    try:
        issues = fetch_repository_issues(owner, repo, max_issues=max_issues)
    except GitHubAPIError as exc:
        logger.warning("Issue analysis unavailable: %s", exc)
        issues = []
        warnings.append(f"GitHub issues could not be fetched: {exc}")
    for gap in gaps:
        gap["related_issues"] = match_issues_to_gap(gap, issues)
        gap["source_evidence"] = [
            next((r.get("source_evidence", "") for r in exceptions
                  if r.get("exception_name") == gap.get("exception_name")), "")
        ]
    potential = [g for g in gaps if g.get("documentation_status") != "documented"]
    demand = rank_by_demand(potential, weights)
    freq = {g.get("exception_name"): g for g in rank_by_frequency(potential)}
    severity = {g.get("exception_name"): g for g in rank_by_severity(potential)}
    for gap in demand:
        name = gap.get("exception_name")
        gap["frequency_rank"] = freq.get(name, {}).get("frequency_rank")
        gap["severity_rank"] = severity.get(name, {}).get("severity_rank")
    tick("Analysis complete")
    all_gaps = sorted(gaps, key=lambda g: (g.get("documentation_status") != "documented", -g.get("occurrences", 0)))
    return {"repository": metadata, "python_files_analyzed": len(file_results),
            "exceptions": exceptions, "gaps": all_gaps, "potential_gaps": demand,
            "issues_fetched": len(issues), "warnings": warnings,
            "analysis_limits": {"max_python_files": max_files, "max_source_file_bytes": MAX_SOURCE_BYTES,
                                "max_repository_size_kb": MAX_REPOSITORY_SIZE_KB,
                                "max_issues": max_issues}}
