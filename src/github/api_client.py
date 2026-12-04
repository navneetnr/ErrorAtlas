"""GitHub REST API client with explicit configuration and network diagnostics."""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path

import requests
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

GITHUB_API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 10
USER_AGENT = "ErrorAtlas/0.1 (+https://github.com/erroratlas)"


class GitHubAPIError(RuntimeError):
    """Raised when a GitHub API call fails."""


def _build_headers() -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _handle_response(response: requests.Response, context: str) -> None:
    if 200 <= response.status_code < 300:
        return
    try:
        body = response.json()
        message = body.get("message", "") if isinstance(body, dict) else ""
    except ValueError:
        message = response.text[:200]

    status = response.status_code
    if status == 301:
        raise GitHubAPIError(f"{context}: Repository moved (301) to {response.headers.get('Location', 'unknown destination')}.")
    if status == 401:
        raise GitHubAPIError(f"{context}: GitHub API returned 401: authentication failed; check whether GITHUB_TOKEN is valid and unexpired.")
    if status == 403:
        remaining = response.headers.get("X-RateLimit-Remaining", "?")
        if remaining == "0" or "rate limit" in str(message).casefold():
            raise GitHubAPIError(f"{context}: GitHub API returned 403: rate limit exceeded (remaining: {remaining}). Set GITHUB_TOKEN in .env for higher limits.")
        raise GitHubAPIError(f"{context}: GitHub API returned 403: access denied. {message}")
    if status == 404:
        raise GitHubAPIError(f"{context}: Repository not found or inaccessible (404). GitHub said: {message!r}")
    if status == 422:
        raise GitHubAPIError(f"{context}: GitHub API validation failed (422). {message}")
    if status == 429:
        raise GitHubAPIError(f"{context}: GitHub API returned 429: too many requests. Retry after {response.headers.get('Retry-After', 'unknown')} seconds.")
    if 500 <= status < 600:
        raise GitHubAPIError(f"{context}: GitHub server error ({status}). Try again later.")
    raise GitHubAPIError(f"{context}: Unexpected HTTP status {status}. Message: {message!r}")


def _exception_chain_text(exc: BaseException) -> str:
    """Collect nested requests/urllib3/socket errors without exposing request headers."""
    parts, pending, seen = [], [exc], set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        parts.append(str(current))
        for child in (getattr(current, "reason", None), current.__cause__, current.__context__):
            if isinstance(child, BaseException):
                pending.append(child)
        pending.extend(arg for arg in current.args if isinstance(arg, BaseException))
    return " ".join(parts).casefold()


def _network_failure_message(exc: BaseException) -> str:
    details = _exception_chain_text(exc)
    if isinstance(exc, requests.exceptions.SSLError) or "certificate verify failed" in details or "sslerror" in details:
        return "SSL certificate verification failed. Check the system certificate store or HTTPS inspection proxy."
    if isinstance(exc, requests.exceptions.ProxyError) or "proxyerror" in details or "proxy connection" in details:
        return "Proxy connection failed. Check HTTPS_PROXY/HTTP_PROXY and proxy access."
    if isinstance(exc, requests.exceptions.Timeout):
        return f"Request timed out after {DEFAULT_TIMEOUT_SECONDS}s."
    if isinstance(exc, requests.exceptions.ConnectionError):
        if any(term in details for term in ("getaddrinfo failed", "name or service not known", "nodename nor servname", "temporary failure in name resolution")):
            return "DNS resolution error for api.github.com. Check DNS configuration."
        if any(term in details for term in ("10061", "connection refused", "actively refused")):
            return "Connection refused while connecting to api.github.com:443. Check firewall or proxy settings."
        return f"Connection to api.github.com failed: {str(exc) or type(exc).__name__}."
    return f"Request failed ({type(exc).__name__}): {str(exc)}"


def fetch_repository_metadata(owner: str, repo: str) -> dict:
    """Fetch selected metadata for one public or accessible GitHub repository."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
    context = f"fetch_repository_metadata({owner}/{repo})"
    try:
        response = requests.get(url, headers=_build_headers(), timeout=DEFAULT_TIMEOUT_SECONDS)
    except requests.exceptions.RequestException as exc:
        raise GitHubAPIError(f"{context}: {_network_failure_message(exc)}") from exc
    _handle_response(response, context)
    try:
        data = response.json()
    except ValueError as exc:
        raise GitHubAPIError(f"{context}: GitHub returned invalid JSON.") from exc
    if not isinstance(data, dict):
        raise GitHubAPIError(f"{context}: GitHub returned an unexpected JSON response (expected an object).")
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


def diagnose_github_connection() -> dict:
    """Probe DNS and GitHub's rate-limit endpoint; never return the configured token."""
    token_present = bool(os.environ.get("GITHUB_TOKEN", "").strip())
    result = {
        "backend_status": "ok", "github_reachable": False, "dns_resolved": False,
        "dns_addresses": 0, "http_status": None,
        "authentication_status": "configured_unverified" if token_present else "not_configured",
        "token_configured": token_present, "rate_limit_limit": None,
        "rate_limit_remaining": None, "rate_limit_reset": None,
        "response_time_ms": None, "failure_reason": None,
    }
    try:
        addresses = socket.getaddrinfo("api.github.com", 443, type=socket.SOCK_STREAM)
        result["dns_resolved"] = True
        result["dns_addresses"] = len({address[4][0] for address in addresses})
    except OSError as exc:
        result["failure_reason"] = f"DNS resolution error for api.github.com: {exc}"
        return result

    started = time.perf_counter()
    try:
        response = requests.get(f"{GITHUB_API_BASE}/rate_limit", headers=_build_headers(), timeout=DEFAULT_TIMEOUT_SECONDS)
        result["response_time_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["http_status"] = response.status_code
        _handle_response(response, "GitHub connection diagnostic")
        payload = response.json()
        if not isinstance(payload, dict):
            raise GitHubAPIError("GitHub returned an unexpected rate-limit JSON response.")
        result["github_reachable"] = True
        core = payload.get("resources", {}).get("core", {})
        result["rate_limit_limit"] = core.get("limit")
        result["rate_limit_remaining"] = core.get("remaining")
        result["rate_limit_reset"] = core.get("reset")
        result["authentication_status"] = "authenticated" if token_present else "unauthenticated"
    except ValueError:
        result["failure_reason"] = "GitHub returned invalid JSON from the rate-limit endpoint."
    except requests.exceptions.RequestException as exc:
        result["response_time_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["failure_reason"] = _network_failure_message(exc)
    except GitHubAPIError as exc:
        result["failure_reason"] = str(exc)
        if result["http_status"] == 401:
            result["authentication_status"] = "invalid"
        elif result["http_status"] == 403:
            result["authentication_status"] = "restricted" if token_present else "unauthenticated_rate_limited"
    return result
