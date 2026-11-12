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
    mock_get.side_effect = requests.exceptions.ConnectionError()

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "network" in msg.lower()


@patch("src.github.api_client.requests.get")
def test_fetch_metadata_invalid_json(mock_get):
    # 200 OK but body is not valid JSON
    mock_get.return_value = _make_response(200, text="not json at all")

    with pytest.raises(GitHubAPIError) as excinfo:
        fetch_repository_metadata("owner", "repo")

    msg = str(excinfo.value)
    assert "json" in msg.lower()
