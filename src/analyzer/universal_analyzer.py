"""Conservative static-pattern analyzers. Source is parsed as text, never executed."""
from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

PATTERNS = {
 "java": [("throw", r"\bthrow\s+new\s+([\w.]+)\s*\(([^;]*)\)", "exception_raise", .88),
          ("assertion", r"\bassert\s+([^;]+)", "assertion_failure", .82),
          ("catch", r"\bcatch\s*\(\s*([\w.]+)", "exception_handling", .9),
          ("custom_error", r"\bclass\s+(\w+Exception|\w+Error)\s+extends\s+([\w.]+)", "custom_error_definition", .84)],
 "javascript": [("throw", r"\bthrow\s+new\s+([\w.]+)\s*\(([^;\n]*)", "exception_raise", .86),
                ("throw", r"\bthrow\s+([^;\n]+)", "exception_raise", .69),
                ("catch", r"\bcatch\s*\(\s*(\w+)", "exception_handling", .82),
                ("error_return", r"\breturn\s+\{[^}\n]*(?:error|err)\s*:", "error_return", .66),
                ("assertion", r"\bconsole\.assert\s*\(([^)]*)", "assertion_failure", .8)],
 "typescript": [("throw", r"\bthrow\s+new\s+([\w.]+)\s*\(([^;\n]*)", "exception_raise", .86),
                 ("throw", r"\bthrow\s+([^;\n]+)", "exception_raise", .69),
                 ("catch", r"\bcatch\s*\(\s*(\w+)", "exception_handling", .82),
                 ("error_return", r"\breturn\s+\{[^}\n]*(?:error|err)\s*:", "error_return", .66),
                 ("custom_error", r"\bclass\s+(\w+Error)\s+extends\s+Error", "custom_error_definition", .9)],
 "c": [("error_code", r"\breturn\s+(-\d+|ERROR_\w+|ERR_\w+|NULL)\s*;", "error_return", .72),
       ("assertion", r"\bassert\s*\(([^;]*)\)", "assertion_failure", .84),
       ("error_code", r"\b(errno|errno_t)\b", "error_code", .65)],
 "cpp": [("throw", r"\bthrow\s+([\w:]+)(?:\s*\(([^;]*)\))?", "exception_raise", .84),
         ("catch", r"\bcatch\s*\(\s*(?:const\s+)?([\w:]+)", "exception_handling", .88),
         ("error_code", r"\breturn\s+(-\d+|ERROR_\w+|ERR_\w+|nullptr)\s*;", "error_return", .7),
         ("assertion", r"\b(assert|static_assert)\s*\(([^;]*)\)", "assertion_failure", .84)],
 "go": [("panic", r"\bpanic\s*\(([^)]*)\)", "panic", .9),
        ("error_return", r"\breturn\s+([^\n]*\berr\b[^\n]*)", "error_return", .68),
        ("custom_error", r"\btype\s+(\w+Error)\s+struct\b", "custom_error_definition", .86),
        ("assertion", r"\bif\s+err\s*!=\s*nil\s*\{", "error_handling", .72)],
 "php": [("throw", r"\bthrow\s+new\s+([\\\w]+)\s*\(([^;]*)\)", "exception_raise", .86),
         ("catch", r"\bcatch\s*\(\s*([\\\w]+)", "exception_handling", .86),
         ("error_return", r"\breturn\s+(false|null|-\d+)\s*;", "error_return", .68),
         ("custom_error", r"\bclass\s+(\w+Exception)\s+extends\s+", "custom_error_definition", .84)],
 "ruby": [("raise", r"\braise\s+([\w:]+)(?:\s*,\s*([^\n]+))?", "exception_raise", .86),
          ("rescue", r"\brescue\s+([\w:]+)", "exception_handling", .86),
          ("custom_error", r"\bclass\s+(\w+Error)\s*<\s*(?:StandardError|Exception)", "custom_error_definition", .86),
          ("assertion", r"\b(?:raise|fail)\s*(?:\(|\s)([^\n]*)", "exception_raise", .65)],
}

def _make_record(language, relpath, line, category, name, message, evidence, confidence, function=None):
    error_id = hashlib.sha1(f"{language}:{relpath}:{line}:{category}:{name}".encode()).hexdigest()[:12]
    return {"error_id": error_id, "exception_name": name or category, "type": category,
            "language": language, "category": category, "message": message,
            "file": relpath, "line": line, "function": function, "class": None,
            "detection_method": "python_ast" if language == "python" else "language_static_pattern",
            "source_evidence": evidence.strip()[:500], "confidence_score": confidence,
            "confidence": "high" if confidence >= .85 else "medium" if confidence >= .68 else "low",
            "context": {}}

def analyze_source(path: Path, relative_path: str, language: str) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8-sig")
    if language == "python":
        try: tree = ast.parse(text, filename=relative_path)
        except (SyntaxError, ValueError): return []
        lines = text.splitlines(); out=[]
        class V(ast.NodeVisitor):
            def __init__(self): self.scopes=[]
            def visit_FunctionDef(self,node):
                self.scopes.append(node.name); self.generic_visit(node); self.scopes.pop()
            visit_AsyncFunctionDef=visit_FunctionDef
            def visit_Raise(self,node):
                x=node.exc; name=None; msg=None
                if isinstance(x,ast.Call):
                    name=x.func.id if isinstance(x.func,ast.Name) else (x.func.attr if isinstance(x.func,ast.Attribute) else None)
                    if x.args and isinstance(x.args[0],ast.Constant) and isinstance(x.args[0].value,str): msg=x.args[0].value
                elif isinstance(x,ast.Name): name=x.id
                out.append(_make_record(language,relative_path,node.lineno,"exception_raise",name,msg,lines[node.lineno-1],.98,self.scopes[-1] if self.scopes else None))
                self.generic_visit(node)
            def visit_ExceptHandler(self,node):
                name=node.type.id if isinstance(node.type,ast.Name) else None
                out.append(_make_record(language,relative_path,node.lineno,"exception_handling",name,None,lines[node.lineno-1],.98,self.scopes[-1] if self.scopes else None)); self.generic_visit(node)
            def visit_ClassDef(self,node):
                if any((isinstance(b,ast.Name) and b.id.endswith(("Error","Exception"))) for b in node.bases):
                    out.append(_make_record(language,relative_path,node.lineno,"custom_error_definition",node.name,None,lines[node.lineno-1],.95))
                self.generic_visit(node)
            def visit_Assert(self,node): out.append(_make_record(language,relative_path,node.lineno,"assertion_failure","AssertionError",None,lines[node.lineno-1],.95,self.scopes[-1] if self.scopes else None))
        v=V(); v.visit(tree); return out
    specs=PATTERNS.get(language,[]); lines=text.splitlines(); found={}
    def enclosing_function(line_number):
        # Textual hint only; full scope requires the language parser/compiler.
        signature=re.compile(r"\b(?:func\s+(?:\([^)]*\)\s*)?|function\s+|def\s+|(?:public|private|protected|static|async|const|let|var|void|int|auto|[\w<>:*&]+\s+)+)([A-Za-z_$][\w$]*)\s*\(")
        for prior in reversed(lines[max(0,line_number-80):line_number-1]):
            match=signature.search(prior)
            if match: return match.group(1)
        return None
    for pattern_name, pattern, category, confidence in specs:
        for i,line in enumerate(lines,1):
            for match in re.finditer(pattern,line):
                groups=[g for g in match.groups() if g]
                name=groups[0] if groups else category
                msg=groups[1].strip(" '\"`") if len(groups)>1 else None
                if msg and len(msg)>250: msg=None
                key=(i,category,name)
                found.setdefault(key,_make_record(language,relative_path,i,category,name,msg,line,confidence,enclosing_function(i)))
    return list(found.values())
