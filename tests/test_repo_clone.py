"""
Unit tests for src.github.repo_clone.

- clone_repository: mocked subprocess (no network)
- collect_python_files: real filesystem via tmp_path
"""

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from src.github.repo_clone import (
    clone_repository,
    collect_python_files,
    RepositoryCloneError,
)


def _fake_git_clone_creates_dir(cmd, **kwargs):
    target = Path(cmd[-1])
    target.mkdir(parents=True, exist_ok=True)
    (target / ".git").mkdir()
    return MagicMock(returncode=0, stderr="", stdout="")


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone.subprocess.run")
def test_clone_success(mock_run, mock_check_git, tmp_path):
    mock_run.side_effect = _fake_git_clone_creates_dir

    target = clone_repository("psf", "requests", "https://github.com/psf/requests.git", tmp_path)

    assert target == tmp_path / "psf__requests"
    assert target.exists()
    assert (target / ".git").exists()
    mock_run.assert_called_once()


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone.subprocess.run")
def test_clone_postcondition_violation(mock_run, mock_check_git, tmp_path):
    mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")

    with pytest.raises(RepositoryCloneError) as excinfo:
        clone_repository("owner", "repo", "https://github.com/owner/repo.git", tmp_path)

    assert "does not exist" in str(excinfo.value)


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone.subprocess.run")
def test_clone_failure_raises(mock_run, mock_check_git, tmp_path):
    mock_run.return_value = MagicMock(returncode=128, stderr="repo not found", stdout="")

    with pytest.raises(RepositoryCloneError) as excinfo:
        clone_repository("o", "r", "https://github.com/o/r.git", tmp_path)

    assert "128" in str(excinfo.value)


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone.subprocess.run")
def test_clone_reuses_existing(mock_run, mock_check_git, tmp_path):
    target = tmp_path / "psf__requests"
    (target / ".git").mkdir(parents=True)

    result = clone_repository("psf", "requests", "https://github.com/psf/requests.git", tmp_path)

    assert result == target
    mock_run.assert_not_called()


def test_collect_basic(tmp_path):
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.txt").write_text("")
    files = collect_python_files(tmp_path)
    assert len(files) == 1


def test_collect_skips_ignored_dirs(tmp_path):
    (tmp_path / "real.py").write_text("")
    for skip in [".git", "venv", "__pycache__"]:
        (tmp_path / skip).mkdir()
        (tmp_path / skip / "ignored.py").write_text("")

    files = collect_python_files(tmp_path)
    assert len(files) == 1
    assert files[0].name == "real.py"


def test_collect_respects_max_files(tmp_path):
    for i in range(5):
        (tmp_path / f"f{i}.py").write_text("")

    with pytest.raises(RepositoryCloneError):
        collect_python_files(tmp_path, max_files=3)
