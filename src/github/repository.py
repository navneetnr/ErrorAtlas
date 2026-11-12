"""
GitHub repository utilities.

This module handles:
- Parsing and validating GitHub repository URLs
- (Future) Fetching repository metadata
- (Future) Cloning repositories
- (Future) Collecting Python source files
"""

from urllib.parse import urlparse
import re


class InvalidRepositoryURLError(ValueError):
    """Raised when a provided GitHub repository URL is invalid or unsupported."""
    pass


# GitHub allows: owner = alphanumeric + hyphens (cannot start/end with hyphen, but we relax for now)
#               repo  = alphanumeric + hyphens + underscores + dots
_OWNER_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
_REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")

_VALID_HOSTS = {"github.com", "www.github.com"}


def parse_repository_url(url: str) -> dict:
    """
    Parse and validate a GitHub repository URL.

    Accepts only the canonical form:
        https://github.com/{owner}/{repo}
    with optional trailing slash and optional .git suffix.

    Rejects (with clear errors):
        - non-HTTPS URLs
        - non-GitHub hosts
        - sub-page URLs (e.g., /tree/main, /issues)
        - malformed owner/repo names

    Returns:
        dict with keys:
            owner          (str)  e.g. "psf"
            repo           (str)  e.g. "requests"
            normalized_url (str)  e.g. "https://github.com/psf/requests"
            clone_url      (str)  e.g. "https://github.com/psf/requests.git"

    Raises:
        InvalidRepositoryURLError: if URL is invalid/unsupported.
    """
    if not isinstance(url, str) or not url.strip():
        raise InvalidRepositoryURLError("Repository URL must be a non-empty string.")

    url = url.strip()

    # Parse the URL
    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise InvalidRepositoryURLError(f"Could not parse URL: {url!r}") from exc

    # 1. Scheme must be https
    if parsed.scheme.lower() != "https":
        raise InvalidRepositoryURLError(
            f"Only HTTPS GitHub URLs are supported (got scheme {parsed.scheme!r})."
        )

    # 2. Host must be github.com
    host = parsed.hostname.lower() if parsed.hostname else ""
    if host not in _VALID_HOSTS:
        raise InvalidRepositoryURLError(
            f"Only github.com URLs are supported (got host {host!r})."
        )

    # 3. No query string or fragment (they don't make sense for a repo root)
    if parsed.query or parsed.fragment:
        raise InvalidRepositoryURLError(
            "URL must not contain query parameters or fragments."
        )

    # 4. Path must be exactly /{owner}/{repo}
    path = parsed.path.strip("/")
    parts = [p for p in path.split("/") if p]

    if len(parts) < 2:
        raise InvalidRepositoryURLError(
            "URL must include both owner and repository name "
            "(e.g., https://github.com/owner/repo)."
        )
    if len(parts) > 2:
        raise InvalidRepositoryURLError(
            f"URL points to a sub-page (extra path parts: {parts[2:]}). "
            "Please provide the repository root URL only."
        )

    owner, repo = parts[0], parts[1]

    # 5. Strip trailing .git (common when copy-pasting the clone URL)
    if repo.endswith(".git"):
        repo = repo[:-4]

    # 6. Validate owner and repo names
    if not _OWNER_PATTERN.match(owner):
        raise InvalidRepositoryURLError(f"Invalid GitHub owner name: {owner!r}")
    if not _REPO_PATTERN.match(repo) or repo in {".", ".."}:
        raise InvalidRepositoryURLError(f"Invalid GitHub repository name: {repo!r}")

    return {
        "owner": owner,
        "repo": repo,
        "normalized_url": f"https://github.com/{owner}/{repo}",
        "clone_url": f"https://github.com/{owner}/{repo}.git",
    }
