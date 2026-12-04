"""Bounded, non-executing repository inventory for supported source files."""
from __future__ import annotations

import os
from pathlib import Path

from src.github.repo_clone import SKIP_DIR_NAMES, is_safe_repository_file

EXTENSIONS = {
    ".py": "python", ".java": "java", ".js": "javascript", ".jsx": "javascript",
    ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp", ".go": "go",
    ".php": "php", ".rb": "ruby",
}
DOC_EXTENSIONS = {".md", ".rst", ".txt", ".adoc"}
UNSUPPORTED_LANGUAGE_EXTENSIONS = {".rs":"Rust", ".swift":"Swift", ".cs":"C#", ".kt":"Kotlin",
    ".kts":"Kotlin", ".scala":"Scala", ".dart":"Dart", ".ex":"Elixir", ".exs":"Elixir",
    ".lua":"Lua", ".pl":"Perl", ".r":"R", ".m":"Objective-C", ".mm":"Objective-C++"}
DEFAULT_LIMITS = {"max_repository_bytes": 512 * 1024 * 1024, "max_file_bytes": 2 * 1024 * 1024,
                  "max_files": 10000, "timeout_seconds": 120}


def scan_repository(root: Path, *, limits: dict | None = None, tracked_files=None) -> dict:
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Repository path is not a directory: {root}")
    cfg = {**DEFAULT_LIMITS, **(limits or {})}
    tracked = set(tracked_files) if tracked_files is not None else None
    files, docs, unsupported, total_bytes = [], [], [], 0
    unsupported_types = set()
    unsupported_languages = set()
    for current, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES and d.lower() not in {"target", "vendor", "coverage", ".idea", ".vscode"}
                   and not (Path(current) / d).is_symlink()]
        for name in names:
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            if tracked is not None and rel not in tracked:
                continue
            if not is_safe_repository_file(path, root):
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            total_bytes += size
            if total_bytes > cfg["max_repository_bytes"]:
                raise ValueError("Repository exceeds configured total size limit.")
            if len(files) + len(docs) >= cfg["max_files"]:
                raise ValueError("Repository exceeds configured file count limit.")
            ext = path.suffix.lower()
            if ext in EXTENSIONS:
                entry = {"path": path, "relative_path": rel, "language": EXTENSIONS[ext], "size": size}
                if size <= cfg["max_file_bytes"]:
                    files.append(entry)
                else:
                    entry["skip_reason"] = "file_size_limit"
                    unsupported.append(entry)
            elif ext in DOC_EXTENSIONS or name.lower().startswith("readme"):
                if size <= cfg["max_file_bytes"]:
                    docs.append({"path": path, "relative_path": rel, "size": size})
            elif ext:
                unsupported_types.add(ext)
                if ext in UNSUPPORTED_LANGUAGE_EXTENSIONS:
                    unsupported_languages.add(UNSUPPORTED_LANGUAGE_EXTENSIONS[ext])
    return {"root": root, "source_files": sorted(files, key=lambda x: x["relative_path"]),
            "documentation_files": sorted(docs, key=lambda x: x["relative_path"]),
            "unsupported_files": unsupported, "unsupported_file_types": sorted(unsupported_types),
            "unsupported_languages": sorted(unsupported_languages), "total_bytes": total_bytes,
            "languages": sorted({f["language"] for f in files})}
