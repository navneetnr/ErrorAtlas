"""
Unit tests for src.analyzer.ast_analyzer.

Phase 3A + 3B coverage:
- Basic raise extraction (Name, Call, Attribute)
- Message extraction from literal args
- Function context tracking (nested functions, methods, async)
- Try/ExceptHandler extraction (Phase 3B)
- Custom exception class detection (Phase 3B)
- Bare raise tracking (Phase 3B)
- Graceful error handling (syntax errors, missing files)
"""

from pathlib import Path

import pytest

from src.analyzer.ast_analyzer import analyze_file_for_raises


def _write(tmp_path: Path, name: str, source: str) -> Path:
    """Helper: write a .py file under tmp_path and return its path."""
    p = tmp_path / name
    p.write_text(source, encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Phase 3A — basic raise extraction
# ---------------------------------------------------------------------------
def test_simple_raise(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    raise ValueError("bad value")
""")
    r = analyze_file_for_raises(p)
    assert r["status"] == "ok"
    assert len(r["raises"]) == 1
    e = r["raises"][0]
    assert e["exception_name"] == "ValueError"
    assert e["message"] == "bad value"
    assert e["function"] == "foo"


def test_raise_without_message(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    raise KeyError
""")
    r = analyze_file_for_raises(p)
    e = r["raises"][0]
    assert e["exception_name"] == "KeyError"
    assert e["message"] is None


def test_raise_attribute(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    raise os.error("x")
""")
    r = analyze_file_for_raises(p)
    e = r["raises"][0]
    assert e["exception_name"] == "os.error"


def test_raise_at_module_level(tmp_path):
    p = _write(tmp_path, "a.py", "raise RuntimeError('boom')\n")
    r = analyze_file_for_raises(p)
    e = r["raises"][0]
    assert e["function"] is None  # module-level, no enclosing function


def test_nested_function_scoping(tmp_path):
    p = _write(tmp_path, "a.py", """
def outer():
    def inner():
        raise ValueError("deep")
    return inner
""")
    r = analyze_file_for_raises(p)
    e = r["raises"][0]
    assert e["function"] == "inner"  # innermost


def test_async_function_scoping(tmp_path):
    p = _write(tmp_path, "a.py", """
async def afunc():
    raise TimeoutError("async fail")
""")
    r = analyze_file_for_raises(p)
    e = r["raises"][0]
    assert e["function"] == "afunc"
    assert e["exception_name"] == "TimeoutError"


# ---------------------------------------------------------------------------
# Phase 3A — error handling
# ---------------------------------------------------------------------------
def test_missing_file(tmp_path):
    r = analyze_file_for_raises(tmp_path / "does_not_exist.py")
    assert r["status"] == "file_not_found"
    assert r["raises"] == []


def test_syntax_error(tmp_path):
    p = _write(tmp_path, "bad.py", "def broken(:\n    pass\n")
    r = analyze_file_for_raises(p)
    assert r["status"] == "syntax_error"
    assert r["raises"] == []


# ---------------------------------------------------------------------------
# Phase 3B — try/except extraction
# ---------------------------------------------------------------------------
def test_single_except_handler(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    try:
        int("x")
    except ValueError:
        pass
""")
    r = analyze_file_for_raises(p)
    caught = [e for e in r["raises"] if e["type"] == "caught"]
    assert len(caught) == 1
    assert caught[0]["exception_name"] == "ValueError"
    assert caught[0]["function"] == "foo"


def test_multi_except_tuple(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    try:
        pass
    except (TypeError, KeyError):
        pass
""")
    r = analyze_file_for_raises(p)
    caught = [e for e in r["raises"] if e["type"] == "caught"]
    names = sorted(e["exception_name"] for e in caught)
    assert names == ["KeyError", "TypeError"]


def test_bare_except(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    try:
        pass
    except:
        pass
""")
    r = analyze_file_for_raises(p)
    caught = [e for e in r["raises"] if e["type"] == "caught"]
    assert len(caught) == 1
    assert caught[0]["exception_name"] is None  # bare except, no class


# ---------------------------------------------------------------------------
# Phase 3B — bare raise
# ---------------------------------------------------------------------------
def test_bare_raise(tmp_path):
    p = _write(tmp_path, "a.py", """
def foo():
    try:
        pass
    except ValueError:
        raise
""")
    r = analyze_file_for_raises(p)
    bare = [e for e in r["raises"] if e["type"] == "bare_raise"]
    assert len(bare) == 1
    assert bare[0]["exception_name"] is None


# ---------------------------------------------------------------------------
# Phase 3B — custom exception classes
# ---------------------------------------------------------------------------
def test_custom_exception_class(tmp_path):
    p = _write(tmp_path, "a.py", """
class MyError(Exception):
    pass
""")
    r = analyze_file_for_raises(p)
    custom = [e for e in r["raises"] if e["type"] == "custom_class"]
    assert len(custom) == 1
    assert custom[0]["exception_name"] == "MyError"
    assert "Exception" in custom[0]["base_classes"]


def test_custom_exception_inheritance(tmp_path):
    p = _write(tmp_path, "a.py", """
class BaseError(Exception):
    pass

class SpecificError(BaseError):
    pass
""")
    r = analyze_file_for_raises(p)
    custom = [e for e in r["raises"] if e["type"] == "custom_class"]
    assert len(custom) == 2
    names = sorted(e["exception_name"] for e in custom)
    assert names == ["BaseError", "SpecificError"]
    specific = next(e for e in custom if e["exception_name"] == "SpecificError")
    assert "BaseError" in specific["base_classes"]


def test_non_exception_class_ignored(tmp_path):
    p = _write(tmp_path, "a.py", """
class RegularClass:
    pass
""")
    r = analyze_file_for_raises(p)
    custom = [e for e in r["raises"] if e["type"] == "custom_class"]
    assert len(custom) == 0  # RegularClass does not inherit from Exception
