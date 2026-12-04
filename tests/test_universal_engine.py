from pathlib import Path

import pytest

from src.analysis_engine import analyze_target
from src.analyzer.universal_analyzer import analyze_source
from src.core.repository_scanner import scan_repository
from src.documentation.universal_matcher import aggregate_errors, classify_errors


@pytest.mark.parametrize("language,suffix,source,kind", [
    ("python", ".py", "def run():\n raise ValueError('bad input')\n", "exception_raise"),
    ("java", ".java", "class A { void run(){ throw new IllegalArgumentException(\"bad\"); } }", "exception_raise"),
    ("javascript", ".js", "function run(){ throw new Error('bad'); }", "exception_raise"),
    ("typescript", ".ts", "function run(): void { throw new TypeError('bad'); }", "exception_raise"),
    ("c", ".c", "int run(){ assert(0); return -1; }", "assertion_failure"),
    ("cpp", ".cpp", "void run(){ throw std::runtime_error(\"bad\"); }", "exception_raise"),
    ("go", ".go", "func run() { panic(\"bad\") }", "panic"),
    ("php", ".php", "<?php throw new RuntimeException('bad');", "exception_raise"),
    ("ruby", ".rb", "def run; raise ArgumentError, 'bad'; end", "exception_raise"),
])
def test_language_pattern_fixtures(tmp_path, language, suffix, source, kind):
    path=tmp_path/('sample'+suffix); path.write_text(source,encoding="utf-8")
    records=analyze_source(path,path.name,language)
    assert any(x["category"]==kind and x["source_evidence"] for x in records)
    assert all(0 <= x["confidence_score"] <= 1 and x["error_id"] for x in records)


def test_scanner_skips_generated_and_dependency_directories(tmp_path):
    (tmp_path/"node_modules").mkdir(); (tmp_path/"node_modules"/"bad.js").write_text("throw Error()")
    (tmp_path/"src").mkdir(); (tmp_path/"src"/"app.ts").write_text("throw new Error()")
    result=scan_repository(tmp_path)
    assert [x["relative_path"] for x in result["source_files"]]==["src/app.ts"]
    assert result["languages"]==["typescript"]


def test_aggregation_and_documentation_status_evidence():
    errors=[{"language":"go","type":"panic","exception_name":"panic","file":"a.go","line":1,"source_evidence":"panic(\"permission denied\")","confidence":"high"}]
    docs=[{"path":"README.md","content":"The operation fails when the user lacks permission.","sections":[{"title":"Errors"}]}]
    result=classify_errors(aggregate_errors(errors),docs)[0]
    assert result["documentation_status"]=="documented"
    assert result["documentation_evidence"][0]["file"]=="README.md"


def test_cli_pipeline_generates_reports_with_inline_suggestions_only(tmp_path, monkeypatch):
    repo=tmp_path/"repo"; repo.mkdir()
    (repo/"main.go").write_text("package main\nfunc run() { panic(\"broken\") }\n",encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    result=analyze_target(str(repo),output_dir=tmp_path/"reports")
    assert result["repository"]["files_analyzed"]==1
    assert (tmp_path/"reports"/"erroratlas-report.json").is_file()
    assert (tmp_path/"reports"/"erroratlas-report.md").is_file()
    assert result["generated_documentation"]==[]
    assert not (tmp_path/"generated_docs").exists()
    assert result["errors"][0]["documentation_improvement_suggestion"]
