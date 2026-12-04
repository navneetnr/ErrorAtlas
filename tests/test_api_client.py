"""
Unit tests for src.github.api_client.

These tests use mocking (unittest.mock) so no real GitHub API calls are made.
This keeps tests:
  - Fast (no network)
  - Deterministic (no dependency on GitHub being up)
  - Rate-limit friendly (does not consume quota)
"""

from unittest.mock import patch, MagicMock

import pytest
import requests

from src.github.api_client import (
    fetch_repository_metadata,
    GitHubAPIError,
)


def _make_response(status_code: int, json_data=None, headers=None, text: str = "") -> MagicMock:
    """Helper: build a fake requests.Response-like mock."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    mock_response.headers = headers or {}
    mock_response.text = text
    if json_data is not None:
        mock_response.json.return_value = json_data
    else:
        # Simulate JSON parse failure
        mock_response.json.side_effect = ValueError("No JSON")
    return mock_response


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------
@patch("src.github.api_client.requests.get")
def test_fetch_metadata_success(mock_get):
    mock_get.return_value = _make_response(
        200,
        json_data={
            "full_name": "psf/requests",
            "description": "A simple, yet elegant, HTTP library.",
            "stargazers_count": 54628,
            "forks_count": 11505,
            "language": "Python",
            "default_branch": "main",
            "size": 13640,
            "clone_url": "https://github.com/psf/requests.git",
            "html_url": "https://github.com/psf/requests",
        },
    )

    result = fetch_repository_metadata("psf", "requests")

    assert result["full_name"] == "psf/requests"
    assert result["stars"] == 54628
    assert result["language"] == "Python"
    assert result["default_branch"] == "main"
    assert result["clone_url"] == "https://github.com/psf/requests.git"

    # Verify the mock was called exactly once, with the expected URL
    mock_get.assert_called_once()
    called_url = mock_get.call_args[0][0]
    assert called_url == "https://api.github.com/repos/psf/requests"


# ---------------------------------------------------------------------------
# Error responses
# ---------------------------------------------------------------------------
@patch("src.github.api_client.requests.get")
def test_fetch_metadata_404_not_found(mock_get):
    mock_get.return_value = _make_response(
        404, json_data={"message": "Not Found"}
    )

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "nonexistent-repo")

    msg = str(excinfo.value)
    assert "404" in msg
    assert "not found" in msg.lower()


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_403_rate_limit(mock_get):
    mock_get.return_value = _make_response(
        403,
        json_data={"message": "API rate limit exceeded"},
        headers={"X-RateLimit-Remaining": "0"},
    )

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "403" in msg
    assert "rate limit" in msg.lower()
    assert "GITHUB_TOKEN" in msg


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_401_unauthorized(mock_get):
    mock_get.return_value = _make_response(
        401, json_data={"message": "Bad credentials"}
    )

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "401" in msg
    assert "token" in msg.lower()


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_500_server_error(mock_get):
    mock_get.return_value = _make_response(500, text="Internal Server Error")

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "server error" in msg.lower()


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_timeout(mock_get):
    mock_get.side_effect = requests.exceptions.Timeout()

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "timed out" in msg.lower()


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_connection_error(mock_get):
    mock_get.side_effect = requests.exceptions.ConnectionError("socket transport failed")

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "connection to api.github.com failed" in msg.lower()
    assert "internet connection" not in msg.lower()


@patch("src.github.api_client.requests.get")
@pytest.mark.parametrize(("exception", "expected"), [
    (requests.exceptions.SSLError("certificate verify failed"), "SSL certificate verification failed"),
    (requests.exceptions.ProxyError("proxy connection failed"), "Proxy connection failed"),
    (requests.exceptions.Timeout(), "timed out"),
    (requests.exceptions.ConnectionError("[Errno 11001] getaddrinfo failed"), "DNS resolution error"),
    (requests.exceptions.ConnectionError("[WinError 10061] actively refused"), "Connection refused"),
])
def test_fetch_metadata_classifies_transport_failures(mock_get, exception, expected):
    mock_get.side_effect = exception
    with pytest.raises(GitHubAPIError, match=expected):
        fetch_repository_metadata("navneetnr", "DeepFetch_Ai")
    assert mock_get.call_args.args[0] == "https://api.github.com/repos/navneetnr/DeepFetch_Ai"


@patch("src.github.api_client.requests.get")
@pytest.mark.parametrize(("status", "payload", "headers", "expected"), [
    (301, {"message": "Moved"}, {"Location": "https://api.github.com/repos/new/name"}, "moved"),
    (403, {"message": "Resource not accessible"}, {"X-RateLimit-Remaining": "57"}, "access denied"),
    (422, {"message": "Validation Failed"}, {}, "validation failed"),
    (429, {"message": "Too Many Requests"}, {"Retry-After": "5"}, "too many requests"),
])
def test_fetch_metadata_reports_http_status_reason(mock_get, status, payload, headers, expected):
    mock_get.return_value = _make_response(status, json_data=payload, headers=headers)
    with pytest.raises(GitHubAPIError, match=expected):
        fetch_repository_metadata("navneetnr", "DeepFetch_Ai")


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_rejects_json_with_wrong_shape(mock_get):
    mock_get.return_value = _make_response(200, json_data=["unexpected"])
    with pytest.raises(GitHubAPIError, match="expected an object"):
        fetch_repository_metadata("navneetnr", "DeepFetch_Ai")


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_invalid_json(mock_get):
    # 200 OK but body is not valid JSON
    mock_get.return_value = _make_response(200, text="not json at all")

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "json" in msg.lower()


def test_github_diagnostic_reports_dns_http_auth_and_latency(monkeypatch):
    from src.github.api_client import diagnose_github_connection

    monkeypatch.setenv("GITHUB_TOKEN", "diagnostic-secret")
    answers=[(2, 1, 6, "", ("192.0.2.1", 443)), (2, 1, 6, "", ("192.0.2.2", 443))]
    response=MagicMock(status_code=200)
    response.json.return_value={"resources":{"core":{"limit":5000,"remaining":4998,"reset":123}}}
    with patch("src.github.api_client.socket.getaddrinfo", return_value=answers), patch(
        "src.github.api_client.requests.get", return_value=response
    ) as mock_get:
        diagnostic=diagnose_github_connection()
    assert diagnostic["backend_status"]=="ok"
    assert diagnostic["github_reachable"] is True
    assert diagnostic["dns_resolved"] is True
    assert diagnostic["dns_addresses"]==2
    assert diagnostic["http_status"]==200
    assert diagnostic["authentication_status"]=="authenticated"
    assert diagnostic["token_configured"] is True
    assert diagnostic["rate_limit_limit"]==5000
    assert diagnostic["rate_limit_remaining"]==4998
    assert diagnostic["rate_limit_reset"]==123
    assert diagnostic["response_time_ms"] is not None
    assert "diagnostic-secret" not in str(diagnostic)
    assert mock_get.call_args.kwargs["headers"]["Authorization"]=="Bearer diagnostic-secret"


def test_github_diagnostic_reports_dns_failure_without_http_call(monkeypatch):
    from src.github.api_client import diagnose_github_connection

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with patch("src.github.api_client.socket.getaddrinfo", side_effect=OSError("temporary failure")), patch(
        "src.github.api_client.requests.get"
    ) as mock_get:
        diagnostic=diagnose_github_connection()
    assert diagnostic["dns_resolved"] is False
    assert diagnostic["github_reachable"] is False
    assert "DNS resolution error" in diagnostic["failure_reason"]
    mock_get.assert_not_called()
