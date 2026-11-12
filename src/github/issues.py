"""Fetch and associate repository issues with exception documentation gaps."""
from __future__ import annotations

import re
from datetime import datetime, timezone

import requests

from src.github.api_client import (
    DEFAULT_TIMEOUT_SECONDS, GITHUB_API_BASE, GitHubAPIError, _build_headers,
    _handle_response,
)

MAX_ISSUES = 500


def fetch_repository_issues(owner: str, repo: str, max_issues: int = MAX_ISSUES) -> list[dict]:
    """Fetch issues through REST pagination; pull requests are excluded."""
    results: list[dict] = []
    page = 1
    while len(results) < max_issues:
        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"
        try:
            response = requests.get(
                url, headers=_build_headers(), timeout=DEFAULT_TIMEOUT_SECONDS,
                params={"state": "all", "per_page": min(100, max_issues - len(results)), "page": page},
            )
        except requests.exceptions.RequestException as exc:
            raise GitHubAPIError(f"Could not fetch repository issues: {exc}") from exc
        _handle_response(response, f"fetch_repository_issues({owner}/{repo})")
        try:
            batch = response.json()
        except ValueError as exc:
            raise GitHubAPIError("GitHub returned invalid issue JSON.") from exc
        if not isinstance(batch, list):
            raise GitHubAPIError("GitHub returned an unexpected issue response.")
        if not batch:
            break
        for item in batch:
            if "pull_request" in item:
                continue
            results.append({
                "number": item.get("number"), "title": item.get("title") or "",
                "body": item.get("body") or "", "url": item.get("html_url"),
                "created_at": item.get("created_at"), "updated_at": item.get("updated_at"),
                "state": item.get("state"), "labels": [x.get("name", "") for x in item.get("labels", [])],
                "comments": item.get("comments", 0),
            })
            if len(results) >= max_issues:
                break
        if len(batch) < 100:
            break
        page += 1
    return results


def _tokens(value: str) -> set[str]:
    return {x.lower() for x in re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,}", value)}


def match_issues_to_gap(gap: dict, issues: list[dict], now: datetime | None = None) -> list[dict]:
    """Return deduplicated issue evidence with transparent token overlap."""
    now = now or datetime.now(timezone.utc)
    names = {str(gap.get("exception_name") or "").lower()}
    names.update(str(x).lower() for x in gap.get("functions", []))
    names.update(_tokens(" ".join(gap.get("messages", []))))
    names.discard("")
    meaningful = names | _tokens(" ".join(gap.get("messages", [])))
    found: list[dict] = []
    seen: set[str] = set()
    for issue in issues:
        title, body = issue.get("title", ""), issue.get("body", "")
        words = _tokens(f"{title} {body} {' '.join(issue.get('labels', []))}")
        overlap = sorted(meaningful & words)
        # Require exception name, or at least two contextual terms.
        exc = str(gap.get("exception_name") or "").lower()
        score = 1.0 if exc and exc in words else min(1.0, len(overlap) / 3)
        if score < 0.34:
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
