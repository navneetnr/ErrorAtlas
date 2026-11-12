"""
Unit tests for src.github.repository.parse_repository_url.

Covers:
- Valid URL variants (trailing slash, .git suffix, www, whitespace)
- Invalid URLs (http, non-GitHub, sub-pages, malformed)
"""

import pytest

from src.github.repository import (
    parse_repository_url,
    InvalidRepositoryURLError,
)


# ---------------------------------------------------------------------------
# Valid inputs — parser should return the correct dict
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url, expected_owner, expected_repo",
    [
        ("https://github.com/psf/requests", "psf", "requests"),
        ("https://github.com/psf/requests/", "psf", "requests"),
        ("https://github.com/psf/requests.git", "psf", "requests"),
        ("https://www.github.com/psf/requests", "psf", "requests"),
        ("  https://github.com/psf/requests  ", "psf", "requests"),
        ("https://github.com/django/django", "django", "django"),
        ("https://github.com/pallets/flask", "pallets", "flask"),
        # Repo names with dots, underscores, hyphens
        ("https://github.com/owner/repo.name", "owner", "repo.name"),
        ("https://github.com/owner/repo_name", "owner", "repo_name"),
        ("https://github.com/owner/repo-name", "owner", "repo-name"),
    ],
)
def test_parse_valid_urls(url, expected_owner, expected_repo):
    result = parse_repository_url(url)
    assert result["owner"] == expected_owner
    assert result["repo"] == expected_repo
    assert result["normalized_url"] == f"https://github.com/{expected_owner}/{expected_repo}"
    assert result["clone_url"] == f"https://github.com/{expected_owner}/{expected_repo}.git"


# ---------------------------------------------------------------------------
# Invalid inputs — parser should raise InvalidRepositoryURLError
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "invalid_url",
    [
        "",                                             # empty
        "   ",                                          # whitespace only
        "not-a-url",                                    # no scheme
        "ftp://github.com/psf/requests",                # wrong scheme
        "http://github.com/psf/requests",               # http not https
        "https://gitlab.com/user/repo",                 # wrong host
        "https://github.com/psf",                       # missing repo
        "https://github.com/psf/requests/tree/main",    # sub-page
        "https://github.com/psf/requests/issues",       # issues page
        "https://github.com/psf/requests?tab=readme",   # query params
        "https://github.com/psf/requests#readme",       # fragment
    ],
)
def test_parse_invalid_urls(invalid_url):
    with pytest.raises(InvalidRepositoryURLError):
        parse_repository_url(invalid_url)


# ---------------------------------------------------------------------------
# Edge: non-string inputs should fail gracefully
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_input", [None, 123, [], {}])
def test_parse_non_string_input(bad_input):
    with pytest.raises(InvalidRepositoryURLError):
        parse_repository_url(bad_input)
