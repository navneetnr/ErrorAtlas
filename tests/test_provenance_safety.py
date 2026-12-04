from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from src.analysis import analyze_repository
from src.github.repo_clone import (
    RepositoryCloneError,
    collect_python_files,
    is_safe_repository_file,
    prepare_repository,
)
from src.documentation.doc_parser import collect_documentation_files

OLD_SHA = "1" * 40
NEW_SHA = "2" * 40


def _git_fake(remote_sha=NEW_SHA, local_sha=NEW_SHA, *, dirty="", create=True):
    calls = []
    state = {"checked_out": False}

    def run(args, env, cwd=None):
        calls.append((args, env, cwd))
        if args[0] == "ls-remote":
            return subprocess.CompletedProcess(args, 0, f"{remote_sha}\trefs/heads/main\n", "")
        if args[0] == "clone":
            if create:
                target = Path(args[-1])
                target.mkdir(parents=True, exist_ok=True)
                (target / ".git").mkdir()
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "status":
            return subprocess.CompletedProcess(args, 0, dirty, "")
        if args[0] == "checkout":
            state["checked_out"] = True
        if args[0] == "rev-parse":
            sha = remote_sha if state["checked_out"] else local_sha
            return subprocess.CompletedProcess(args, 0, sha + "\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    return run, calls


def test_new_clone_tracks_branch_sha_and_uses_safe_git_configuration(tmp_path):
    fake, calls = _git_fake()
    with patch("src.github.repo_clone._check_git_available"), patch(
        "src.github.repo_clone._run_git", side_effect=fake
    ):
        result = prepare_repository("org", "repo", "https://github.com/org/repo.git", tmp_path, "main")

    assert result["branch"] == "main"
    assert result["commit_sha"] == NEW_SHA
    assert result["cache_status"] == "cloned"
    clone_call = next(args for args, _, _ in calls if args[0] == "clone")
    assert "--no-checkout" in clone_call
    assert any(args[0] == "checkout" and args[-1] == NEW_SHA for args, _, _ in calls)
    for _, env, _ in calls:
        assert env["GIT_CONFIG_NOSYSTEM"] == "1"
        assert env["GIT_CONFIG_GLOBAL"]
        assert env["GIT_LFS_SKIP_SMUDGE"] == "1"
        assert env["GIT_CONFIG_KEY_0"] == "core.hooksPath"
        assert Path(env["GIT_CONFIG_VALUE_0"]).name == "empty-hooks"
        assert Path(env["GIT_CONFIG_VALUE_0"]).parent.parent == tmp_path


def test_matching_clean_cache_is_reused_without_fetch_or_checkout(tmp_path):
    target = tmp_path / "org__repo"
    (target / ".git").mkdir(parents=True)
    fake, calls = _git_fake(remote_sha=NEW_SHA, local_sha=NEW_SHA)
    with patch("src.github.repo_clone._check_git_available"), patch(
        "src.github.repo_clone._run_git", side_effect=fake
    ):
        result = prepare_repository("org", "repo", "https://github.com/org/repo.git", tmp_path, "main")
    assert result["cache_status"] == "reused"
    assert result["commit_sha"] == NEW_SHA
    assert not any(args[0] in {"clone", "fetch", "checkout"} for args, _, _ in calls)


def test_changed_remote_branch_refreshes_cache_to_verified_sha(tmp_path):
    target = tmp_path / "org__repo"
    (target / ".git").mkdir(parents=True)
    fake, calls = _git_fake(remote_sha=NEW_SHA, local_sha=OLD_SHA)
    with patch("src.github.repo_clone._check_git_available"), patch(
        "src.github.repo_clone._run_git", side_effect=fake
    ):
        result = prepare_repository("org", "repo", "https://github.com/org/repo.git", tmp_path, "main")
    assert result["cache_status"] == "refreshed"
    assert result["commit_sha"] == NEW_SHA
    assert any(args[0] == "fetch" for args, _, _ in calls)
    assert any(args[0] == "checkout" and args[-1] == NEW_SHA for args, _, _ in calls)


def test_unverifiable_remote_does_not_claim_cache_is_fresh(tmp_path):
    (tmp_path / "org__repo" / ".git").mkdir(parents=True)
    with patch("src.github.repo_clone._check_git_available"), patch(
        "src.github.repo_clone._run_git", side_effect=RepositoryCloneError("network unavailable")
    ):
        with pytest.raises(RepositoryCloneError, match="network unavailable"):
            prepare_repository("org", "repo", "https://github.com/org/repo.git", tmp_path, "main")


def test_dirty_cached_checkout_is_neither_analyzed_nor_overwritten(tmp_path):
    (tmp_path / "org__repo" / ".git").mkdir(parents=True)
    fake, _ = _git_fake(dirty=" M src/module.py\n")
    with patch("src.github.repo_clone._check_git_available"), patch(
        "src.github.repo_clone._run_git", side_effect=fake
    ):
        with pytest.raises(RepositoryCloneError, match="local changes"):
            prepare_repository("org", "repo", "https://github.com/org/repo.git", tmp_path, "main")


def test_python_symlink_to_outside_checkout_is_excluded(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("raise RuntimeError('outside')\n", encoding="utf-8")
    try:
        (root / "escape.py").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation is not available: {exc}")
    assert collect_python_files(root) == []


def test_documentation_symlink_to_outside_checkout_is_excluded(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("External documentation", encoding="utf-8")
    try:
        (root / "README.md").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation is not available: {exc}")
    assert collect_documentation_files(root) == []
    assert not is_safe_repository_file(root / "README.md", root)


def test_repository_name_cannot_escape_cache_directory(tmp_path):
    with patch("src.github.repo_clone._check_git_available"):
        with pytest.raises(RepositoryCloneError, match="outside the configured cache"):
            prepare_repository("../foo", "escape", "https://github.com/org/repo.git", tmp_path, "main")


def test_file_collection_can_be_pinned_to_commit_tracked_paths(tmp_path):
    root = tmp_path / "checkout"
    (root / "src").mkdir(parents=True)
    (root / "src" / "tracked.py").write_text("", encoding="utf-8")
    (root / "src" / "ignored.py").write_text("", encoding="utf-8")
    (root / "README.md").write_text("Tracked docs", encoding="utf-8")
    (root / "LOCAL.md").write_text("Untracked local file", encoding="utf-8")
    tracked = {"src/tracked.py", "README.md"}
    assert [p.relative_to(root).as_posix() for p in collect_python_files(root, tracked_files=tracked)] == [
        "src/tracked.py"
    ]
    assert [d["path"] for d in collect_documentation_files(root, tracked_files=tracked)] == ["README.md"]


def test_resolved_file_outside_checkout_is_rejected(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("", encoding="utf-8")
    assert not is_safe_repository_file(outside, root)


def test_symlink_paths_are_rejected_even_when_platform_cannot_create_them(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    candidate = root / "link.py"
    with patch.object(type(candidate), "is_symlink", return_value=True):
        assert not is_safe_repository_file(candidate, root)


def test_inherited_git_config_overrides_are_discarded(tmp_path, monkeypatch):
    from src.github.repo_clone import _isolated_git_env

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "filter.bad.smudge")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "malicious command")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    safe = _isolated_git_env(hooks)
    assert safe["GIT_CONFIG_COUNT"] == "7"
    assert safe["GIT_CONFIG_KEY_0"] == "core.hooksPath"
    assert safe["GIT_CONFIG_VALUE_0"] == str(hooks)
    assert safe["GIT_CONFIG_VALUE_0"] != "malicious command"
    assert safe["GIT_CONFIG_KEY_1"] == "core.fsmonitor"
    assert safe["GIT_CONFIG_VALUE_1"] == "false"
    assert safe["GIT_CONFIG_KEY_2"] == "credential.helper"
    assert safe["GIT_CONFIG_VALUE_2"] == ""
    assert safe["GIT_CONFIG_VALUE_3"] == "never"


def test_pipeline_records_relative_source_locations_and_provenance(tmp_path):
    root = tmp_path / "checkout"
    source_dir = root / "src"
    source_dir.mkdir(parents=True)
    source = source_dir / "sample.py"
    source.write_text(
        "def run():\n"
        "    raise ValueError('first failure')\n"
        "    raise ValueError('second failure')\n",
        encoding="utf-8",
    )
    metadata = {
        "full_name": "org/repo", "description": "", "stars": 1, "forks": 0,
        "language": "Python", "default_branch": "main", "size_kb": 10,
        "clone_url": "https://github.com/org/repo.git", "html_url": "https://github.com/org/repo",
    }
    checkout = {"path": root, "branch": "main", "commit_sha": NEW_SHA, "cache_status": "refreshed"}
    with patch("src.analysis.fetch_repository_metadata", return_value=metadata), patch(
        "src.analysis.prepare_repository", return_value=checkout
    ), patch("src.analysis.fetch_repository_issues_with_stats", return_value=([], {
        "owner": "org", "repository": "repo", "endpoint": "https://api.github.com/repos/org/repo/issues",
        "status": "ok", "reason": "No issue records.", "total_api_records": 0,
        "actual_issues": 0, "pull_requests_excluded": 0, "duplicates_removed": 0,
        "pages_fetched": 1, "rate_limit_remaining": "59",
    })):
        result = analyze_repository("https://github.com/org/repo.git", data_dir=tmp_path / "cache")

    gap = next(g for g in result["gaps"] if g["exception_name"] == "ValueError" and g["type"] == "raised")
    assert {loc["file"] for loc in gap["locations"]} == {"src/sample.py"}
    assert [loc["line"] for loc in gap["locations"]] == [2, 3]
    assert [loc["source_evidence"] for loc in gap["locations"]] == [
        "raise ValueError('first failure')", "raise ValueError('second failure')"
    ]
    assert result["provenance"]["input_url"] == "https://github.com/org/repo.git"
    assert result["provenance"]["owner"] == "org"
    assert result["provenance"]["repository"] == "repo"
    assert result["provenance"]["branch"] == "main"
    assert result["provenance"]["commit_sha"] == NEW_SHA
    assert result["provenance"]["cache_status"] == "refreshed"
    assert result["provenance"]["methodology_version"]
    assert result["provenance"]["configuration"]["demand_weights"]["recurrence"] == 0.3
    assert "Z" in result["provenance"]["analyzed_at"]
    assert result["github_issue_stats"]["status"] == "ok"
    assert result["github_issue_stats"]["total_api_records"] == 0
    assert result["github_issue_stats"]["relevant_issues"] == 0
    assert "no issue records" in result["github_issue_stats"]["reason"].lower()
    assert result["all_fetched_issues"] == []
    assert gap["documentation_improvement_suggestion"]
