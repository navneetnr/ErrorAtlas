"""
AST analyzer for extracting exception-related information from Python source.

Phase 3A: Raise extraction with function context.
Phase 3B: ExceptHandler, custom exception classes, bare raise, discriminator field.
"""

import ast
from pathlib import Path
from typing import Optional


_BUILTIN_EXCEPTION_BASES = {
    "BaseException", "Exception", "KeyboardInterrupt", "SystemExit",
    "ArithmeticError", "AssertionError", "AttributeError", "BufferError",
    "EOFError", "ImportError", "LookupError", "MemoryError",
    "NameError", "OSError", "ReferenceError", "RuntimeError",
    "StopIteration", "SyntaxError", "SystemError", "TypeError",
    "ValueError", "Warning",
    "IOError", "EnvironmentError", "ZeroDivisionError", "IndexError",
    "KeyError", "FileNotFoundError", "PermissionError", "TimeoutError",
    "ConnectionError", "NotImplementedError", "UnicodeError",
}


class ExceptionVisitor(ast.NodeVisitor):
    """
    Walks an AST tree and collects exception-related facts.

    Each record has a 'type' field:
        raised | bare_raise | caught | custom_class
    """

    def __init__(self, file_path: str):
        self.file_path = file_path
        self._scope_stack: list[str] = []
        self.records: list[dict] = []
        self._custom_exception_classes: set[str] = set()

    def _push_scope(self, name: str) -> None:
        self._scope_stack.append(name)

    def _pop_scope(self) -> None:
        if self._scope_stack:
            self._scope_stack.pop()

    def _current_scope(self) -> Optional[str]:
        return self._scope_stack[-1] if self._scope_stack else None

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._push_scope(node.name)
        try:
            self.generic_visit(node)
        finally:
            self._pop_scope()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._push_scope(node.name)
        try:
            self.generic_visit(node)
        finally:
            self._pop_scope()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        base_names = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                base_names.append(base.id)
            elif isinstance(base, ast.Attribute):
                base_names.append(_render_attribute(base))
        if self._is_exception_class(base_names):
            self._custom_exception_classes.add(node.name)
            self.records.append({
                "type": "custom_class",
                "line": node.lineno,
                "col": node.col_offset,
                "function": self._current_scope(),
                "exception_name": node.name,
                "message": None,
                "base_classes": base_names,
                "extraction_type": "class_definition",
            })
        self.generic_visit(node)

    def _is_exception_class(self, base_names: list[str]) -> bool:
        for name in base_names:
            leaf = name.rsplit(".", 1)[-1] if "." in name else name
            if leaf in _BUILTIN_EXCEPTION_BASES:
                return True
            if name in self._custom_exception_classes:
                return True
        return False

    def visit_Raise(self, node: ast.Raise) -> None:
        info = {
            "type": "raised",
            "line": node.lineno,
            "col": node.col_offset,
            "function": self._current_scope(),
            "exception_name": None,
            "message": None,
            "extraction_type": "unknown",
        }
        exc = node.exc
        if exc is None:
            info["type"] = "bare_raise"
            info["extraction_type"] = "bare_raise"
        elif isinstance(exc, ast.Name):
            info["exception_name"] = exc.id
            info["extraction_type"] = "direct_name"
        elif isinstance(exc, ast.Attribute):
            info["exception_name"] = _render_attribute(exc)
            info["extraction_type"] = "attribute"
        elif isinstance(exc, ast.Call):
            func = exc.func
            if isinstance(func, ast.Name):
                info["exception_name"] = func.id
            elif isinstance(func, ast.Attribute):
                info["exception_name"] = _render_attribute(func)
            info["message"] = _extract_literal_message(exc.args)
            info["extraction_type"] = "call"
        else:
            info["extraction_type"] = "dynamic"
        self.records.append(info)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        handler_type = node.type
        line = node.lineno
        col = getattr(node, "col_offset", 0)
        context = self._current_scope()

        if handler_type is None:
            self.records.append({
                "type": "caught", "line": line, "col": col,
                "function": context, "exception_name": None, "message": None,
                "extraction_type": "bare_except",
            })
        elif isinstance(handler_type, ast.Name):
            self.records.append({
                "type": "caught", "line": line, "col": col,
                "function": context, "exception_name": handler_type.id,
                "message": None, "extraction_type": "except_handler",
            })
        elif isinstance(handler_type, ast.Attribute):
            self.records.append({
                "type": "caught", "line": line, "col": col,
                "function": context, "exception_name": _render_attribute(handler_type),
                "message": None, "extraction_type": "except_handler",
            })
        elif isinstance(handler_type, ast.Tuple):
            for elem in handler_type.elts:
                if isinstance(elem, ast.Name):
                    name = elem.id
                elif isinstance(elem, ast.Attribute):
                    name = _render_attribute(elem)
                else:
                    name = None
                self.records.append({
                    "type": "caught", "line": line, "col": col,
                    "function": context, "exception_name": name,
                    "message": None, "extraction_type": "tuple_except",
                })
        self.generic_visit(node)


def _render_attribute(node: ast.Attribute) -> str:
    parts: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    return ".".join(reversed(parts))


def _extract_literal_message(args: list) -> Optional[str]:
    if not args:
        return None
    first = args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    return None


def analyze_file_for_raises(file_path: Path) -> dict:
    """
    Parse a Python file and return all exception-related facts.
    Never raises — errors returned as data.
    """
    file_path = Path(file_path)
    result = {"file": str(file_path), "status": "ok", "raises": []}

    if not file_path.is_file():
        result["status"] = "file_not_found"
        result["error"] = f"File not found: {file_path}"
        return result

    try:
        source = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        result["status"] = "encoding_error"
        result["error"] = f"Could not decode as UTF-8: {exc}"
        return result
    except OSError as exc:
        result["status"] = "other_error"
        result["error"] = f"Could not read file: {exc}"
        return result

    try:
        tree = ast.parse(source, filename=str(file_path))
    except SyntaxError as exc:
        result["status"] = "syntax_error"
        result["error"] = f"Syntax error at line {exc.lineno}: {exc.msg}"
        return result
    except ValueError as exc:
        result["status"] = "syntax_error"
        result["error"] = f"Parse error: {exc}"
        return result

    visitor = ExceptionVisitor(file_path=str(file_path))
    try:
        visitor.visit(tree)
    except Exception as exc:
        result["status"] = "other_error"
        result["error"] = f"Visitor failure: {exc}"
        return result

    result["raises"] = visitor.records
    return result
