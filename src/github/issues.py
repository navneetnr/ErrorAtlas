"""Fetch and associate repository issues with exception documentation gaps."""
from __future__ import annotations

import re
import logging
from datetime import datetime, timezone

import requests

from src.github.api_client import (
    DEFAULT_TIMEOUT_SECONDS, GITHUB_API_BASE, GitHubAPIError, _build_headers,
    _handle_response, _network_failure_message,
)

MAX_ISSUES = 500
logger = logging.getLogger(__name__)

def fetch_repository_issues_with_stats(owner: str, repo: str, max_issues: int = MAX_ISSUES) -> tuple[list[dict], dict]:
    """Fetch repository issue records and return actual issues plus transparent fetch metrics."""
    if max_issues < 0:
        raise ValueError("max_issues must be non-negative")
    endpoint = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"
    results: list[dict] = []
    seen: set[str] = set()
    stats = {"owner": owner, "repository": repo, "endpoint": endpoint,
             "total_api_records": 0, "actual_issues_before_deduplication": 0,
             "actual_issues": 0, "pull_requests_excluded": 0,
             "duplicates_removed": 0, "pages_fetched": 0,
             "rate_limit_remaining": None, "status": "ok", "reason": None}
    page = 1
    batch = []
    if max_issues == 0:
        stats.update(status="not_requested", reason="Configured issue limit is zero.")
        return results, stats
    logger.info("Fetching GitHub issues owner=%s repository=%s endpoint=%s", owner, repo, endpoint)
    with requests.Session() as session:
        while stats["actual_issues_before_deduplication"] < max_issues:
            page_size = min(100, max_issues - stats["actual_issues_before_deduplication"])
            try:
                response = session.get(endpoint, headers=_build_headers(), timeout=DEFAULT_TIMEOUT_SECONDS,
                    params={"state": "all", "per_page": page_size, "page": page})
            except requests.exceptions.Timeout as exc:
                stats.update(status="error", reason=f"GitHub issue network request failed: {_network_failure_message(exc)}")
                logger.warning("GitHub issues timeout owner=%s repository=%s page=%s", owner, repo, page)
                raise GitHubAPIError(stats["reason"]) from exc
            except requests.exceptions.RequestException as exc:
                stats.update(status="error", reason=f"GitHub issue network request failed: {_network_failure_message(exc)}")
                logger.warning("GitHub issues network error owner=%s repository=%s page=%s: %s", owner, repo, page, exc)
                raise GitHubAPIError(stats["reason"]) from exc
            stats["rate_limit_remaining"] = response.headers.get("X-RateLimit-Remaining")
            logger.info("GitHub issues response owner=%s repository=%s page=%s status=%s rate_limit_remaining=%s",
                        owner, repo, page, response.status_code, stats["rate_limit_remaining"])
            try:
                _handle_response(response, f"GET {endpoint} page={page}")
            except GitHubAPIError as exc:
                stats.update(status="error", reason=str(exc))
                logger.error("GitHub issues API error owner=%s repository=%s endpoint=%s page=%s status=%s message=%s",
                             owner, repo, endpoint, page, response.status_code, exc)
                raise
            try:
                batch = response.json()
            except ValueError as exc:
                stats.update(status="error", reason="GitHub returned invalid JSON for the issue endpoint.")
                logger.error("GitHub issues invalid JSON owner=%s repository=%s page=%s status=%s",
                             owner, repo, page, response.status_code)
                raise GitHubAPIError(stats["reason"]) from exc
            if not isinstance(batch, list):
                stats.update(status="error", reason="GitHub returned a non-list issue response.")
                logger.error("GitHub issues unexpected JSON shape owner=%s repository=%s page=%s",
                             owner, repo, page)
                raise GitHubAPIError(stats["reason"])
            stats["pages_fetched"] += 1
            stats["total_api_records"] += len(batch)
            logger.info("GitHub issues page owner=%s repository=%s page=%s records=%s",
                        owner, repo, page, len(batch))
            for item in batch:
                if not isinstance(item, dict):
                    continue
                if "pull_request" in item:
                    stats["pull_requests_excluded"] += 1
                    continue
                stats["actual_issues_before_deduplication"] += 1
                identity = str(item.get("id") or item.get("html_url") or item.get("number") or "").casefold()
                if identity and identity in seen:
                    stats["duplicates_removed"] += 1
                    continue
                if identity:
                    seen.add(identity)
                if len(results) < max_issues:
                    results.append({
                        "id": item.get("id"), "number": item.get("number"),
                        "title": item.get("title") or "", "body": item.get("body") or "",
                        "url": item.get("html_url"), "created_at": item.get("created_at"),
                        "updated_at": item.get("updated_at"), "state": item.get("state"),
                        "labels": [x.get("name", "") for x in item.get("labels", []) if isinstance(x, dict)],
                        "comments": item.get("comments", 0),
                    })
            if not batch or len(batch) < page_size:
                break
            page += 1
    stats["unique_actual_issues"] = len(results)
    stats["actual_issues"] = stats["actual_issues_before_deduplication"]
    stats["total_fetched_records"] = stats["total_api_records"]
    stats["duplicate_issues"] = stats["duplicates_removed"]
    stats["failed_requests"] = 0
    stats["records_returned_on_last_page"] = 0 if not stats["pages_fetched"] else len(batch)
    if stats["total_api_records"] == 0:
        stats["reason"] = "GitHub returned no issue or pull-request records; the repository may have no issues."
    elif not results:
        stats["reason"] = "All retrieved records were pull requests or duplicates; no actual issues remained."
    elif stats["duplicates_removed"]:
        stats["reason"] = "Issue records were deduplicated by GitHub ID/URL."
    logger.info("GitHub issues complete owner=%s repository=%s pages=%s api_records=%s actual_issues=%s prs_excluded=%s duplicates=%s rate_limit_remaining=%s",
        owner, repo, stats["pages_fetched"], stats["total_api_records"], stats["actual_issues"],
        stats["pull_requests_excluded"], stats["duplicates_removed"], stats["rate_limit_remaining"])
    return results, stats


def fetch_repository_issues(owner: str, repo: str, max_issues: int = MAX_ISSUES) -> list[dict]:
    """Backwards-compatible list API; returns actual issues with pull requests excluded."""
    issues, _stats = fetch_repository_issues_with_stats(owner, repo, max_issues=max_issues)
    return issues


def _tokens(value: str) -> set[str]:
    return {x.lower() for x in re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,}", value)}


def match_issues_to_gap(gap: dict, issues: list[dict], now: datetime | None = None) -> list[dict]:
    """Return deduplicated issue evidence with transparent token overlap."""
    now = now or datetime.now(timezone.utc)
    names = _tokens(" ".join(str(gap.get(key) or "") for key in ("exception_name", "class")))
    names.update(_tokens(" ".join(str(x) for x in gap.get("functions", []))))
    names.update(_tokens(" ".join(str(x) for x in gap.get("messages", []))))
    names.update(_tokens(" ".join(str(x) for x in gap.get("source_evidence", []))))
    names.discard("")
    meaningful = names | _tokens(" ".join(gap.get("messages", [])))
    found: list[dict] = []
    seen: set[str] = set()
    for issue in issues:
        title, body = issue.get("title", ""), issue.get("body", "")
        words = _tokens(f"{title} {body} {' '.join(issue.get('labels', []))}")
        overlap = sorted(meaningful & words)
        error_tokens = _tokens(str(gap.get("exception_name") or ""))
        score = 1.0 if error_tokens and error_tokens <= words else min(1.0, len(overlap) / 3)
        if score < 0.30:
            continue
        identity = str(issue.get("url") or issue.get("number") or title).casefold()
        if identity in seen:
            continue
        seen.add(identity)
        try:
            updated = datetime.fromisoformat((issue.get("updated_at") or "").replace("Z", "+00:00"))
            age_days = max(0, (now - updated).days)
        except (ValueError, TypeError):
            age_days = None
        found.append({**issue, "relevance": round(score, 3), "matched_terms": overlap, "age_days": age_days})
    return found
