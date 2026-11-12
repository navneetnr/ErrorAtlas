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
    _check_git_available()

    base_dir = Path(base_dir)
    base_dir.mkdir(parents=True, exist_ok=True)

    target_dir = base_dir / f"{owner}__{repo}"

    # Reuse if already cloned
    if (target_dir / ".git").exists():
        return target_dir

    # Never recursively remove user data. A partial or unrelated target requires
    # manual cleanup/renaming before a clone can safely proceed.
    if target_dir.exists():
        raise RepositoryCloneError(
            f"Clone target already exists but is not a Git checkout: {target_dir}. "
            "Move it aside or choose another data directory."
        )

    cmd = [
        "git", "clone",
        "--depth", "1",
        "--single-branch",
        "--quiet",
        clone_url,
        str(target_dir),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT_SECONDS,
            shell=False,  # CRITICAL: prevents command injection
        )
    except subprocess.TimeoutExpired as exc:
        raise RepositoryCloneError(
            f"git clone timed out after {CLONE_TIMEOUT_SECONDS}s for {clone_url}."
        ) from exc
    except OSError as exc:
        raise RepositoryCloneError(f"Could not execute git: {exc}") from exc

    if result.returncode != 0:
        raise RepositoryCloneError(
            f"git clone failed (exit {result.returncode}) for {clone_url}. "
            f"stderr: {result.stderr.strip()[:500]}"
        )

    # Post-condition: git reported success, but did it actually create the dir?
    if not target_dir.exists():
        raise RepositoryCloneError(
            f"git clone reported success (exit 0) but target directory "
            f"does not exist: {target_dir}"
        )

    return target_dir


def collect_python_files(repo_root: Path, max_files: int = DEFAULT_MAX_FILES) -> list[Path]:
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

    for current_root, dirs, files in os.walk(repo_root):
        # Prune in-place: mutate dirs so os.walk does not descend into them.
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES]

        for filename in files:
            if filename.endswith(".py"):
                py_files.append(Path(current_root) / filename)
                if len(py_files) > max_files:
                    raise RepositoryCloneError(
                        f"Repository has more than {max_files} Python files. "
                        "Analysis aborted to avoid excessive scan time. "
                        "Consider raising max_files if this is expected."
                    )

    # Deterministic ordering — important for reproducible reports/tests
    py_files.sort()
    return py_files
