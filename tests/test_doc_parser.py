"""
Unit tests for src.documentation.doc_parser.

Phase 4A coverage:
- Markdown text stripping
- RST text stripping
- Docstring extraction (module/class/function)
- Doc file collection with skip patterns
- Corpus building
"""

from pathlib import Path

import pytest

from src.documentation.doc_parser import (
    strip_markdown,
    strip_rst,
    extract_docstring_records,
    collect_documentation_files,
    build_documentation_corpus,
)


def _write(tmp_path: Path, rel_path: str, content: str) -> Path:
    p = tmp_path / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# strip_markdown
# ---------------------------------------------------------------------------
def test_markdown_strips_headers():
    text = "# Title\n\nSome content.\n\n## Section\n\nMore content."
    plain, sections = strip_markdown(text)
    assert "Title" in plain
    assert "Section" in plain
    assert "Some content." in plain
    # Headers become sections
    titles = [s["title"] for s in sections]
    assert "Title" in titles
    assert "Section" in titles


def test_markdown_preserves_inline_code_content():
    text = "Use `ValueError` when invalid."
    plain, _ = strip_markdown(text)
    assert "ValueError" in plain
    assert "`" not in plain


def test_markdown_preserves_code_blocks():
    text = "Example:\n\n```python\nraise ValueError('bad')\n```\n"
    plain, _ = strip_markdown(text)
    assert "raise ValueError('bad')" in plain


def test_markdown_strips_link_syntax():
    text = "See [documentation](https://example.com) here."
    plain, _ = strip_markdown(text)
    assert "documentation" in plain
    assert "https://example.com" not in plain or "(" not in plain


def test_markdown_strips_bold_italic():
    text = "This is **bold** and *italic*."
    plain, _ = strip_markdown(text)
    assert "bold" in plain
    assert "italic" in plain
    assert "**" not in plain


# ---------------------------------------------------------------------------
# strip_rst
# ---------------------------------------------------------------------------
def test_rst_strips_section_headers():
    text = "Title\n=====\n\nSome content.\n\nSection\n-------\n\nMore."
    plain, sections = strip_rst(text)
    assert "Title" in plain
    assert "Section" in plain
    titles = [s["title"] for s in sections]
    assert "Title" in titles
    assert "Section" in titles


def test_rst_preserves_inline_literals():
    text = "Use ``ValueError`` when invalid."
    plain, _ = strip_rst(text)
    assert "ValueError" in plain


def test_rst_strips_directives_keeps_content():
    text = ".. note::\n\n   This is important.\n"
    plain, _ = strip_rst(text)
    assert "important" in plain


# ---------------------------------------------------------------------------
# extract_docstring_records
# ---------------------------------------------------------------------------
def test_extract_module_docstring(tmp_path):
    p = _write(tmp_path, "m.py", '"""Module docstring."""\nx = 1\n')
    recs = extract_docstring_records(p)
    assert len(recs) >= 1
    assert any("Module docstring" in r["docstring"] for r in recs)


def test_extract_class_and_function_docstrings(tmp_path):
    p = _write(tmp_path, "m.py", """
class Foo:
    '''Foo class doc.'''
    def bar(self):
        '''Bar method doc.'''
        pass
""")
    recs = extract_docstring_records(p)
    names = [r["name"] for r in recs]
    assert "Foo" in names
    assert "bar" in names


def test_extract_handles_syntax_error(tmp_path):
    p = _write(tmp_path, "bad.py", "def broken(:\n")
    recs = extract_docstring_records(p)
    assert recs == []  # graceful degradation


def test_extract_handles_missing_file(tmp_path):
    recs = extract_docstring_records(tmp_path / "nope.py")
    assert recs == []


# ---------------------------------------------------------------------------
# collect_documentation_files
# ---------------------------------------------------------------------------
def test_collect_finds_readme_and_md(tmp_path):
    _write(tmp_path, "README.md", "# Hi")
    _write(tmp_path, "docs/advanced.md", "# Adv")
    files = collect_documentation_files(tmp_path)
    paths = {f["path"] for f in files}
    assert "README.md" in paths
    assert any("advanced.md" in p for p in paths)


def test_collect_finds_rst_user_docs(tmp_path):
    _write(tmp_path, "docs/user/guide.rst", "Guide\n=====\n")
    files = collect_documentation_files(tmp_path)
    assert any("guide.rst" in f["path"] for f in files)


def test_collect_skips_github_templates(tmp_path):
    _write(tmp_path, "README.md", "# Hi")
    _write(tmp_path, ".github/ISSUE_TEMPLATE/bug.md", "template")
    files = collect_documentation_files(tmp_path)
    paths = {f["path"] for f in files}
    assert not any(".github" in p for p in paths)


# ---------------------------------------------------------------------------
# build_documentation_corpus — integration
# ---------------------------------------------------------------------------
def test_corpus_includes_files_and_docstrings(tmp_path):
    _write(tmp_path, "README.md", "# Project\n\nThis raises ValueError on bad input.")
    _write(tmp_path, "src/mod.py", '"""Module doc."""\ndef f():\n    """Func doc."""\n    pass\n')

    corpus = build_documentation_corpus(tmp_path)

    assert "documentation_files" in corpus
    assert "docstrings" in corpus
    assert len(corpus["documentation_files"]) >= 1
    assert len(corpus["docstrings"]) >= 1
    # Readme should mention ValueError
    readme = next(f for f in corpus["documentation_files"] if "README" in f["path"])
    assert "ValueError" in readme["content"]


def test_corpus_empty_repo(tmp_path):
    corpus = build_documentation_corpus(tmp_path)
    assert corpus["documentation_files"] == []
    assert corpus["docstrings"] == []
