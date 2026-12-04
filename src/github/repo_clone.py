"""
Repository cloning and Python file collection.

Separated from repository.py (URL parsing) to follow single-responsibility:
- repository.py: pure URL parsing, no I/O
- repo_clone.py: filesystem + git operations

Design notes:
- Uses `git clone --depth 1` for speed/size (we only need the latest snapshot).
- Idempotent: if target dir already exists, reuses it.
- Skips irrelevant directories during file collection.
- Safety cap on total file count to avoid pathological repos.
- Post-condition: after a successful clone, verifies target dir exists.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


# Directories to skip during Python file collection.
# Extend this list if you discover other irrelevant dirs in real repos.
SKIP_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    "node_modules",
    "bower_components",
    "build",
    "dist",
    ".tox",
    ".pytest_cache",
    "site-packages",
    ".mypy_cache",
    ".ruff_cache",
}

DEFAULT_MAX_FILES = 10_000
CLONE_TIMEOUT_SECONDS = 120  # 2 min — plenty even for large repos with --depth 1


class RepositoryCloneError(RuntimeError):
    """Raised when cloning or filesystem operations fail."""
    pass


def _check_git_available() -> None:
    """Fail fast if git is not installed/on PATH."""
    if shutil.which("git") is None:
        raise RepositoryCloneError(
            "git is not installed or not on PATH. "
            "Please install git and re-run."
        )


def clone_repository(owner: str, repo: str, clone_url: str, base_dir: Path) -> Path:
    """
    Clone a GitHub repository into base_dir/{owner}__{repo}.

    Idempotent: if the target directory already contains a .git folder,
    skips cloning and returns the existing path.

    Args:
        owner: Repository owner (e.g., "psf").
        repo:  Repository name  (e.g., "requests").
        clone_url: HTTPS clone URL (validated upstream).
        base_dir: Parent directory for clones (e.g., data/repositories/).

    Returns:
        Path to the cloned repository directory.

    Raises:
        RepositoryCloneError: if git is missing, clone fails, or
            post-condition is violated (git reports success but folder missing).
    """
    # Retain the original public API. Callers that need freshness/provenance
    # should use prepare_repository below.
    info = prepare_repository(owner, repo, clone_url, base_dir, branch=None)
    return info["path"]


def _isolated_git_env(hooks_dir: Path) -> dict[str, str]:
    """Drop inherited Git overrides and disable system/global config and hooks."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": "7",
        "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": str(hooks_dir),
        "GIT_CONFIG_KEY_1": "core.fsmonitor",
        "GIT_CONFIG_VALUE_1": "false",
        "GIT_CONFIG_KEY_2": "credential.helper",
        "GIT_CONFIG_VALUE_2": "",
        "GIT_CONFIG_KEY_3": "protocol.allow",
        "GIT_CONFIG_VALUE_3": "never",
        "GIT_CONFIG_KEY_4": "protocol.https.allow",
        "GIT_CONFIG_VALUE_4": "always",
        "GIT_CONFIG_KEY_5": "protocol.file.allow",
        "GIT_CONFIG_VALUE_5": "never",
        "GIT_CONFIG_KEY_6": "protocol.ext.allow",
        "GIT_CONFIG_VALUE_6": "never",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_TERMINAL_PROMPT": "0",
    })
    return env


def _run_git(args: list[str], *, env: dict[str, str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
            timeout=CLONE_TIMEOUT_SECONDS, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RepositoryCloneError(f"Git command timed out: {args[0]}") from exc
    except OSError as exc:
        raise RepositoryCloneError(f"Could not execute Git: {exc}") from exc
    if result.returncode:
        details = (result.stderr or "").strip()[:500]
        raise RepositoryCloneError(f"Git command failed ({args[0]}, exit {result.returncode}): {details}")
    return result


def is_safe_repository_file(path: Path, repo_root: Path) -> bool:
    """Reject symlinks and any file whose resolved path escapes the checkout."""
    path, repo_root = Path(path), Path(repo_root)
    try:
        if path.is_symlink():
            return False
        path.resolve(strict=True).relative_to(repo_root.resolve(strict=True))
        return path.is_file()
    except (OSError, RuntimeError, ValueError):
        return False


def prepare_repository(
    owner: str, repo: str, clone_url: str, base_dir: Path, branch: str | None,
) -> dict:
    """Fetch the current branch revision safely and return pinned provenance.

    Existing checkouts are reused only when their clean HEAD matches the remote
    branch SHA. Dirty checkouts are rejected rather than overwritten. No offline
    fallback is claimed: inability to verify the remote produces an error.
    """
    _check_git_available()
    base_dir = Path(base_dir)
    base_dir.mkdir(parents=True, exist_ok=True)
    resolved_base = base_dir.resolve()
    target_dir = base_dir / f"{owner}__{repo}"
    try:
        target_dir.resolve(strict=False).relative_to(resolved_base)
    except ValueError as exc:
        raise RepositoryCloneError("Repository owner/name resolves outside the configured cache directory.") from exc
    if target_dir.is_symlink():
        raise RepositoryCloneError("Clone target must not be a symbolic link.")
    if target_dir.exists() and not (target_dir / ".git").is_dir():
        raise RepositoryCloneError(
            f"Clone target already exists but is not a Git checkout: {target_dir}. "
            "Move it aside or choose another data directory."
        )

    # The temporary, empty hook directory is created outside the checkout.
    # System/global Git configuration is disabled, so configured filters and
    # fsmonitor commands are not inherited from the user's machine.
    with tempfile.TemporaryDirectory(prefix=".erroratlas-hooks-", dir=base_dir) as hook_temp:
        hooks_dir = Path(hook_temp) / "empty-hooks"
        hooks_dir.mkdir()
        env = _isolated_git_env(hooks_dir)
        if not branch:
            head = _run_git(["ls-remote", "--symref", clone_url, "HEAD"], env=env)
            branch_ref = next((line.split()[1] for line in head.stdout.splitlines()
                               if line.startswith("ref:") and line.rstrip().endswith("HEAD")), None)
            if not branch_ref or not branch_ref.startswith("refs/heads/"):
                raise RepositoryCloneError("Could not identify the remote default branch.")
            branch = branch_ref.removeprefix("refs/heads/")
        ref = f"refs/heads/{branch}"
        remote_result = _run_git(["ls-remote", "--exit-code", "--heads", clone_url, ref], env=env)
        remote_sha = next((line.split()[0] for line in remote_result.stdout.splitlines()
                           if len(line.split()) == 2 and line.split()[1] == ref), None)
        if not remote_sha or not all(ch in "0123456789abcdefABCDEF" for ch in remote_sha):
            raise RepositoryCloneError(f"Could not resolve remote branch {branch!r} to a commit SHA.")

        cache_status = "cloned"
        if not target_dir.exists():
            _run_git([
                "clone", "--depth", "1", "--single-branch", "--branch", branch,
                "--no-checkout", "--quiet", clone_url, str(target_dir),
            ], env=env)
            if not target_dir.is_dir() or not (target_dir / ".git").is_dir():
                raise RepositoryCloneError("Git clone completed without creating a valid checkout.")
        else:
            local_result = _run_git(["rev-parse", "--verify", "HEAD^{commit}"], env=env, cwd=target_dir)
            local_sha = local_result.stdout.strip()
            status = _run_git(["status", "--porcelain", "--untracked-files=all"], env=env, cwd=target_dir)
            if status.stdout.strip():
                raise RepositoryCloneError(
                    "Cached checkout contains local changes or untracked files; refusing to analyze or overwrite it."
                )
            if local_sha == remote_sha:
                cache_status = "reused"
                actual = local_sha
            else:
                cache_status = "refreshed"
                actual = None

        if cache_status != "reused":
            refspec = f"+{ref}:refs/remotes/origin/{branch}"
            _run_git(["fetch", "--depth", "1", "origin", refspec], env=env, cwd=target_dir)
            _run_git(["checkout", "--force", "--detach", remote_sha], env=env, cwd=target_dir)
            actual = _run_git(["rev-parse", "--verify", "HEAD^{commit}"], env=env, cwd=target_dir).stdout.strip()

        if actual != remote_sha:
            raise RepositoryCloneError(
                f"Analyzed checkout SHA {actual!r} does not match verified remote SHA {remote_sha!r}."
            )
        tracked = _run_git(
            ["ls-files", "-z", "--", "*.py", "*.java", "*.js", "*.jsx", "*.mjs", "*.cjs",
             "*.ts", "*.tsx", "*.c", "*.h", "*.cpp", "*.hpp", "*.cc", "*.go", "*.php", "*.rb",
             "*.md", "*.rst", "*.txt", "*.adoc", "README*"], env=env, cwd=target_dir
        ).stdout.split("\0")
        tracked_files = sorted(path.replace("\\", "/") for path in tracked if path)
        return {"path": target_dir, "branch": branch, "commit_sha": actual,
                "cache_status": cache_status, "tracked_files": tracked_files}


def collect_python_files(
    repo_root: Path, max_files: int = DEFAULT_MAX_FILES,
    tracked_files: set[str] | list[str] | None = None,
) -> list[Path]:
    """
    Recursively collect all .py files under repo_root, skipping irrelevant dirs.

    Args:
        repo_root: Root of a cloned repository.
        max_files: Safety cap; raise if exceeded (avoid pathological repos).

    Returns:
        Sorted list of Path objects (absolute paths).

    Raises:
        RepositoryCloneError: if repo_root is not a directory, or file cap is exceeded.
    """
    repo_root = Path(repo_root)
    if not repo_root.is_dir():
        raise RepositoryCloneError(f"Not a directory: {repo_root}")

    py_files: list[Path] = []
    tracked = set(tracked_files) if tracked_files is not None else None

    for current_root, dirs, files in os.walk(repo_root):
        # Prune in-place: mutate dirs so os.walk does not descend into them.
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES
                   and not (Path(current_root) / d).is_symlink()]

        for filename in files:
            if filename.endswith(".py"):
                path = Path(current_root) / filename
                if tracked is not None and path.relative_to(repo_root).as_posix() not in tracked:
                    continue
                if not is_safe_repository_file(path, repo_root):
                    continue
                py_files.append(path)
                if len(py_files) > max_files:
                    raise RepositoryCloneError(
                        f"Repository has more than {max_files} Python files. "
                        "Analysis aborted to avoid excessive scan time. "
                        "Consider raising max_files if this is expected."
                    )

    # Deterministic ordering — important for reproducible reports/tests
    py_files.sort()
    return py_files
