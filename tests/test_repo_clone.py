"""
Unit tests for src.github.repo_clone.

- clone_repository: mocked subprocess (no network)
- collect_python_files: real filesystem via tmp_path
"""

from pathlib import Path
import subprocess
from unittest.mock import patch, MagicMock

import pytest

from src.github.repo_clone import (
    clone_repository,
    collect_python_files,
    RepositoryCloneError,
)


_SHA = "a" * 40


def _fake_git_runner(*, create_checkout=True, fail_clone=False):
    checked_out = {"value": False}

    def run(args, env, cwd=None):
        if args[:2] == ["ls-remote", "--symref"]:
            out = "ref: refs/heads/main\tHEAD\n" + f"{_SHA}\tHEAD\n"
            return subprocess.CompletedProcess(args, 0, out, "")
        if args[0] == "ls-remote":
            return subprocess.CompletedProcess(args, 0, f"{_SHA}\trefs/heads/main\n", "")
        if args[0] == "clone":
            if fail_clone:
                raise RepositoryCloneError("mock clone failure")
            if create_checkout:
                target = Path(args[-1])
                target.mkdir(parents=True, exist_ok=True)
                (target / ".git").mkdir()
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "status":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "checkout":
            checked_out["value"] = True
        if args[0] == "rev-parse":
            return subprocess.CompletedProcess(args, 0, _SHA + "\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    return run


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone._run_git")
def test_clone_success(mock_run, mock_check_git, tmp_path):
    fake = _fake_git_runner()
    mock_run.side_effect = fake

    target = clone_repository("psf", "requests", "https://github.com/psf/requests.git", tmp_path)

    assert target == tmp_path / "psf__requests"
    assert target.exists()
    assert (target / ".git").exists()
    assert any(call.args[0][0] == "clone" for call in mock_run.call_args_list)


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone._run_git")
def test_clone_postcondition_violation(mock_run, mock_check_git, tmp_path):
    mock_run.side_effect = _fake_git_runner(create_checkout=False)

    with pytest.raises(RepositoryCloneError) as excinfo:
        clone_repository("owner", "repo", "https://github.com/owner/repo.git", tmp_path)

    assert "valid checkout" in str(excinfo.value)


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone._run_git")
def test_clone_failure_raises(mock_run, mock_check_git, tmp_path):
    mock_run.side_effect = _fake_git_runner(fail_clone=True)

    with pytest.raises(RepositoryCloneError) as excinfo:
        clone_repository("o", "r", "https://github.com/o/r.git", tmp_path)

    assert "mock clone failure" in str(excinfo.value)


@patch("src.github.repo_clone._check_git_available")
@patch("src.github.repo_clone._run_git")
def test_clone_reuses_existing(mock_run, mock_check_git, tmp_path):
    mock_run.side_effect = _fake_git_runner()
    target = tmp_path / "psf__requests"
    (target / ".git").mkdir(parents=True)

    result = clone_repository("psf", "requests", "https://github.com/psf/requests.git", tmp_path)

    assert result == target
    assert any(call.args[0][0] == "ls-remote" for call in mock_run.call_args_list)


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
