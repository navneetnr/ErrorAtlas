"""
GitHub REST API client.

This module provides:
- fetch_repository_metadata: GET /repos/{owner}/{repo}
- (Future) fetch_issues: GET /repos/{owner}/{repo}/issues

Design notes:
- Optional authentication via GITHUB_TOKEN env var (loaded from .env).
- Timeouts are mandatory (10s) to avoid hanging on network issues.
- All API-level failures raise GitHubAPIError with a clear message.
"""

import os
from typing import Optional

import requests
from dotenv import load_dotenv


# Load .env (safe if file absent — load_dotenv does nothing)
load_dotenv()

GITHUB_API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 10
# GitHub requires a User-Agent; omitting it results in 403 Forbidden.
USER_AGENT = "ErrorAtlas/0.1 (+https://github.com/erroratlas)"


class GitHubAPIError(RuntimeError):
    """Raised when a GitHub API call fails (network, auth, rate-limit, 404, etc.)."""
    pass


def _build_headers() -> dict:
    """Construct HTTP headers, including optional Authorization from GITHUB_TOKEN."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _handle_response(response: requests.Response, context: str) -> None:
    """
    Translate non-2xx responses into descriptive GitHubAPIError messages.
    Does nothing on 2xx.
    """
    if 200 <= response.status_code < 300:
        return

    # Try to extract GitHub's error message if present
    try:
        body = response.json()
        message = body.get("message", "")
    except ValueError:
        message = response.text[:200]

    if response.status_code == 404:
        raise GitHubAPIError(
            f"{context}: Repository not found or is private (404). "
            f"GitHub said: {message!r}"
        )
    if response.status_code == 403:
        # Rate-limit is the most common cause
        remaining = response.headers.get("X-RateLimit-Remaining", "?")
        raise GitHubAPIError(
            f"{context}: Access forbidden or rate limit exceeded (403). "
            f"Remaining quota: {remaining}. "
            "Set GITHUB_TOKEN in .env for higher limits."
        )
    if response.status_code == 401:
        raise GitHubAPIError(
            f"{context}: Unauthorized (401). Your GITHUB_TOKEN may be invalid or expired."
        )
    if 500 <= response.status_code < 600:
        raise GitHubAPIError(
            f"{context}: GitHub server error ({response.status_code}). Try again later."
        )

    raise GitHubAPIError(
        f"{context}: Unexpected HTTP status {response.status_code}. "
        f"Message: {message!r}"
    )


def fetch_repository_metadata(owner: str, repo: str) -> dict:
    """
    Fetch and return selected metadata for a GitHub repository.

    Args:
        owner: Repository owner (e.g., "psf").
        repo:  Repository name  (e.g., "requests").

    Returns:
        dict with keys:
            full_name, description, stars, forks, language,
            default_branch, size_kb, clone_url, html_url

    Raises:
        GitHubAPIError: on any network/API failure.
    """
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
    headers = _build_headers()
    context = f"fetch_repository_metadata({owner}/{repo})"

    try:
        response = requests.get(url, headers=headers, timeout=DEFAULT_TIMEOUT_SECONDS)
    except requests.exceptions.Timeout as exc:
        raise GitHubAPIError(f"{context}: Request timed out after {DEFAULT_TIMEOUT_SECONDS}s.") from exc
    except requests.exceptions.ConnectionError as exc:
        raise GitHubAPIError(f"{context}: Network error — check your internet connection.") from exc
    except requests.exceptions.RequestException as exc:
        raise GitHubAPIError(f"{context}: Request failed — {exc}") from exc

    _handle_response(response, context)

    try:
        data = response.json()
    except ValueError as exc:
        raise GitHubAPIError(f"{context}: Response was not valid JSON.") from exc

    # Select only what we need — the raw response has 80+ fields we don't use.
    return {
        "full_name": data.get("full_name"),
        "description": data.get("description"),
        "stars": data.get("stargazers_count", 0),
        "forks": data.get("forks_count", 0),
        "language": data.get("language"),
        "default_branch": data.get("default_branch"),
        "size_kb": data.get("size", 0),
        "clone_url": data.get("clone_url"),
        "html_url": data.get("html_url"),
    }
