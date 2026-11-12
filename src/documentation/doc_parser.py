"""
Documentation parser for Phase 4A.

Collects and normalizes:
- README.md and other markdown files (skipping .github/ templates)
- reStructuredText (.rst) files under docs/ (skipping dev/community)
- Python docstrings (module, class, function level)

Outputs a searchable corpus for later gap detection:
    {
      "repo_root": str,
      "documentation_files": [
          {"path": rel_path, "type": "markdown"|"rst",
           "content": plain_text, "sections": [{title, level, line}]},
      ],
      "docstrings": [
          {"file": str, "type": "module"|"class"|"function"|"async_function",
           "name": str, "docstring": str, "line": int},
      ],
    }

Known limitations:
- Text stripping is regex-based, not full parsing (sufficient for
  exception-name matching; may include minor formatting artifacts)
- RST directives are dropped; their content may or may not be preserved
  depending on indentation
"""

import ast
import os
import re
from pathlib import Path
from typing import Optional

from src.github.repo_clone import is_safe_repository_file


# Directories that never contain user-facing documentation
_SKIP_DIR_NAMES = {
    ".git", ".hg", ".svn",
    "venv", ".venv", "env",
    "__pycache__", "node_modules", "bower_components",
    "build", "dist", ".tox", ".pytest_cache", "site-packages",
    ".mypy_cache", ".ruff_cache",
}

# Doc-relative paths to skip (repo-relative prefixes, lowercase match)
_SKIP_PATH_PREFIXES = (
    ".github/",
    "docs/dev/",
    "docs/community/",
    "tests/",
    "test/",
)

_SKIP_FILE_NAMES = {
    "authors.rst", "authors.md",
    "history.md", "history.rst",
    "changelog.md", "changelog.rst",
    "changelog.txt",
    "contributors.md", "contributors.rst",
}
MAX_DOCUMENTATION_FILE_BYTES = 2 * 1024 * 1024
MAX_DOCUMENTATION_FILES = 1000


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_MD_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_MD_UNDERSCORE_BOLD_RE = re.compile(r"__([^_]+)__")
_MD_UNDERSCORE_ITALIC_RE = re.compile(r"(?<!_)_([^_]+)_(?!_)")
_MD_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_MD_LIST_MARKER_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_MD_BLOCKQUOTE_RE = re.compile(r"^\s*>\s?")


def strip_markdown(text: str) -> tuple[str, list[dict]]:
    """
    Strip markdown syntax, return (plain_text, sections).

    Sections are derived from headings (# Title, ## Sub, etc.).
    """
    lines = text.splitlines()
    out_lines: list[str] = []
    sections: list[dict] = []
    in_code_block = False

    for i, line in enumerate(lines, start=1):
        stripped = line.strip()

        # Code fences: toggle and keep content lines
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue

        if in_code_block:
            out_lines.append(line)
            continue

        # Heading
        m = _MD_HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            sections.append({"title": title, "level": level, "line": i})
            out_lines.append(title)
            continue

        # Inline transforms
        s = _MD_LINK_RE.sub(r"\1", line)
        s = _MD_BOLD_RE.sub(r"\1", s)
        s = _MD_UNDERSCORE_BOLD_RE.sub(r"\1", s)
        s = _MD_ITALIC_RE.sub(r"\1", s)
        s = _MD_UNDERSCORE_ITALIC_RE.sub(r"\1", s)
        s = _MD_INLINE_CODE_RE.sub(r"\1", s)
        s = _MD_LIST_MARKER_RE.sub("", s)
        s = _MD_BLOCKQUOTE_RE.sub("", s)

        out_lines.append(s)

    return "\n".join(out_lines), sections


# ---------------------------------------------------------------------------
# reStructuredText
# ---------------------------------------------------------------------------
_RST_UNDERLINE_RE = re.compile(r"^([=\-~^\"'#*+`])\1{2,}\s*$")
_RST_DIRECTIVE_RE = re.compile(r"^\s*\.\.\s")
_RST_INLINE_LITERAL_RE = re.compile(r"``([^`]+)``")
_RST_ROLE_RE = re.compile(r":[a-zA-Z][\w:]*:`([^`]+)`")
_RST_LINK_RE = re.compile(r"`([^`<]+)\s*<[^>]+>`_")


def strip_rst(text: str) -> tuple[str, list[dict]]:
    """
    Strip reStructuredText syntax, return (plain_text, sections).

    Sections are detected by the underline convention (Title + ====).
    Directives (lines starting with '..') are dropped.
    """
    lines = text.splitlines()
    out_lines: list[str] = []
    sections: list[dict] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Section: current line is title if NEXT line is an underline
        if i + 1 < len(lines) and _RST_UNDERLINE_RE.match(lines[i + 1]) and stripped:
            level_char = lines[i + 1].strip()[0]
            # Map char to pseudo-level based on appearance order — simpler: use char
            level = {"=": 1, "-": 2, "~": 3, "^": 4}.get(level_char, 5)
            sections.append({"title": stripped, "level": level, "line": i + 1})
            out_lines.append(stripped)
            i += 2  # skip underline
            continue

        # Directives and comments — drop the directive line, keep any indented content? 
        # For simplicity: drop the line entirely (Phase 4A limitation).
        if _RST_DIRECTIVE_RE.match(line):
            i += 1
            continue

        # Inline transforms
        s = _RST_INLINE_LITERAL_RE.sub(r"\1", line)
        s = _RST_ROLE_RE.sub(r"\1", s)
        s = _RST_LINK_RE.sub(r"\1", s)

        out_lines.append(s)
        i += 1

    return "\n".join(out_lines), sections


# ---------------------------------------------------------------------------
# Docstrings
# ---------------------------------------------------------------------------
def extract_docstring_records(file_path: Path) -> list[dict]:
    """
    Extract module/class/function docstrings from a Python file.

    Returns [] on any read/parse error — never raises.
    """
    file_path = Path(file_path)
    if not file_path.is_file():
        return []

    try:
        source = file_path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError):
        return []

    try:
        tree = ast.parse(source, filename=str(file_path))
    except (SyntaxError, ValueError):
        return []

    records: list[dict] = []
    for node in ast.walk(tree):
        # ast.get_docstring only accepts Module, ClassDef, FunctionDef, AsyncFunctionDef
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        doc = ast.get_docstring(node)
        if not doc:
            continue

        if isinstance(node, ast.Module):
            records.append({
                "file": str(file_path),
                "type": "module",
                "name": "<module>",
                "docstring": doc,
                "line": 1,
            })
        elif isinstance(node, ast.ClassDef):
            records.append({
                "file": str(file_path),
                "type": "class",
                "name": node.name,
                "docstring": doc,
                "line": node.lineno,
            })
        elif isinstance(node, ast.FunctionDef):
            records.append({
                "file": str(file_path),
                "type": "function",
                "name": node.name,
                "docstring": doc,
                "line": node.lineno,
            })
        elif isinstance(node, ast.AsyncFunctionDef):
            records.append({
                "file": str(file_path),
                "type": "async_function",
                "name": node.name,
                "docstring": doc,
                "line": node.lineno,
            })

    return records


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------
def _should_skip(rel_path: str) -> bool:
    """True if the file path should be excluded from documentation corpus."""
    rel_lower = rel_path.replace("\\", "/").lower()
    for prefix in _SKIP_PATH_PREFIXES:
        if rel_lower.startswith(prefix):
            return True
    filename = rel_lower.rsplit("/", 1)[-1]
    if filename in _SKIP_FILE_NAMES:
        return True
    return False


def _detect_type(path: Path) -> Optional[str]:
    suffix = path.suffix.lower()
    if suffix == ".md":
        return "markdown"
    if suffix == ".rst":
        return "rst"
    return None


def collect_documentation_files(
    repo_root: Path, tracked_files: set[str] | list[str] | None = None,
) -> list[dict]:
    """
    Find all documentation files (.md, .rst) under repo_root.

    Skips known-irrelevant directories (like .github/, docs/dev/) and
    returns entries with relative paths + detected type.
    """
    repo_root = Path(repo_root)
    if not repo_root.is_dir():
        return []

    results: list[dict] = []
    tracked = set(tracked_files) if tracked_files is not None else None

    for current_root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIR_NAMES]

        for filename in files:
            full = Path(current_root) / filename
            try:
                rel = full.relative_to(repo_root).as_posix()
            except ValueError:
                continue
            doc_type = _detect_type(full)
            if doc_type is None:
                continue
            if _should_skip(rel):
                continue
            if tracked is not None and rel not in tracked:
                continue
            if len(results) >= MAX_DOCUMENTATION_FILES:
                return results
            if not is_safe_repository_file(full, repo_root):
                continue
            try:
                if full.stat().st_size > MAX_DOCUMENTATION_FILE_BYTES:
                    continue
            except OSError:
                continue
            results.append({
                "path": rel,
                "abs_path": str(full),
                "type": doc_type,
            })

    results.sort(key=lambda x: x["path"])
    return results


# ---------------------------------------------------------------------------
# Corpus builder
# ---------------------------------------------------------------------------
def build_documentation_corpus(
    repo_root: Path, tracked_files: set[str] | list[str] | None = None,
) -> dict:
    """
    Build a searchable documentation corpus for a repository.

    Combines:
      - Markdown / RST files (plain-text stripped, with sections)
      - Python docstrings (module/class/function)
    """
    repo_root = Path(repo_root)
    corpus: dict = {
        "repo_root": str(repo_root),
        "documentation_files": [],
        "docstrings": [],
    }

    if not repo_root.is_dir():
        return corpus

    # Documentation files
    for entry in collect_documentation_files(repo_root, tracked_files=tracked_files):
        abs_path = Path(entry["abs_path"])
        try:
            raw = abs_path.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError):
            continue

        if entry["type"] == "markdown":
            plain, sections = strip_markdown(raw)
        elif entry["type"] == "rst":
            plain, sections = strip_rst(raw)
        else:
            plain, sections = raw, []

        corpus["documentation_files"].append({
            "path": entry["path"],
            "type": entry["type"],
            "content": plain,
            "sections": sections,
        })

    # Python docstrings — reuse repo_clone.collect_python_files
    try:
        from src.github.repo_clone import collect_python_files
        py_files = collect_python_files(repo_root, tracked_files=tracked_files)
    except Exception:
        py_files = []

    for pf in py_files:
        try:
            rel = pf.relative_to(repo_root).as_posix()
        except ValueError:
            rel = str(pf)
        for rec in extract_docstring_records(pf):
            # Convert absolute path in record to relative for consistency
            rec_copy = dict(rec)
            rec_copy["file"] = rel
            corpus["docstrings"].append(rec_copy)

    return corpus
