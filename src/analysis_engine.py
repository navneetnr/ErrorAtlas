"""Universal CLI analysis pipeline; never imports or runs repository code."""
from __future__ import annotations

import time
import re
from pathlib import Path

from src.analyzer.registry import DEFAULT_ANALYZER_REGISTRY
from src.core.repository_scanner import DEFAULT_LIMITS, scan_repository
from src.documentation.doc_parser import strip_markdown, strip_rst
from src.documentation.universal_matcher import aggregate_errors, classify_errors
from src.github.api_client import fetch_repository_metadata, GitHubAPIError
from src.github.issues import fetch_repository_issues_with_stats, match_issues_to_gap
from src.github.repo_clone import prepare_repository
from src.github.repository import parse_repository_url
from src.prioritization.frequency import rank_by_frequency
from src.prioritization.severity import rank_by_severity
from src.prioritization.developer_demand import rank_by_demand

def _docs(entries):
    out=[]
    for item in entries:
        try: raw=item["path"].read_text(encoding="utf-8-sig")
        except (OSError,UnicodeError): continue
        ext=item["path"].suffix.lower()
        content,sections=strip_markdown(raw) if ext==".md" else strip_rst(raw) if ext==".rst" else (raw,[])
        out.append({"path":item["relative_path"],"content":content,"sections":sections})
    return out

def _source_comment_docs(scan):
    """Index documentation comments/docstrings without treating code as prose."""
    entries=[]
    for f in scan["source_files"]:
        try: lines=f["path"].read_text(encoding="utf-8-sig").splitlines()
        except (OSError,UnicodeError): continue
        comments=[]
        for number,line in enumerate(lines,1):
            stripped=line.strip()
            if stripped.startswith(("//","#","*","\"\"\"","'''")):
                content=re.sub(r"^(?://|#|\*|\"\"\"|''')\s?", "", stripped)
                if content: comments.append(content)
            # Includes JS/Java/C-style single-line block comments.
            comments.extend(re.findall(r"/\*\s*(.*?)\s*\*/",line))
        if comments:
            entries.append({"path":f["relative_path"],"content":"\n".join(comments),"sections":[]})
    return entries

def analyze_target(target: str, *, output_dir: Path=Path("reports"),
                   limits: dict|None=None, max_issues: int=300,
                   repository_cache_dir: Path=Path("data/repositories")) -> dict:
    start=time.monotonic(); warnings=[]; repository={}; provenance={"input":target}
    if target.strip().lower().startswith("https://"):
        parsed=parse_repository_url(target); owner,repo=parsed["owner"],parsed["repo"]
        repository=fetch_repository_metadata(owner,repo)
        if not isinstance(repository, dict):
            raise GitHubAPIError(
                f"GitHub returned missing or invalid repository metadata for {owner}/{repo}."
            )
        if not repository.get("clone_url"):
            raise GitHubAPIError(
                f"GitHub repository metadata for {owner}/{repo} is missing its clone URL."
            )
        if repository.get("size_kb",0)>512_000: raise ValueError("GitHub repository metadata exceeds configured size limit.")
        checkout=prepare_repository(owner,repo,parsed["clone_url"],Path(repository_cache_dir),repository.get("default_branch"))
        root=checkout["path"]; tracked=checkout.get("tracked_files")
        provenance.update({"repository_url":parsed["normalized_url"],"branch":checkout["branch"],"commit_sha":checkout["commit_sha"],"cache_status":checkout["cache_status"]})
    else:
        root=Path(target).expanduser().resolve(strict=True); tracked=None
        repository={"full_name":root.name,"local_path":str(root),"language":None,"description":"Local repository"}
    scan=scan_repository(root,limits=limits,tracked_files=tracked)
    raw=[]; analyzed=[]; skipped=[]
    for f in scan["source_files"]:
        if time.monotonic()-start>(limits or {}).get("timeout_seconds",DEFAULT_LIMITS["timeout_seconds"]):
            warnings.append("Analysis timeout reached; remaining files were not analyzed."); break
        analyzer=DEFAULT_ANALYZER_REGISTRY.get(f["language"])
        if analyzer is None:
            skipped.append({"file":f["relative_path"],"reason":"Language detected, but analysis is not yet supported."})
            continue
        try: found=analyzer(f["path"],f["relative_path"],f["language"])
        except (OSError,UnicodeError) as exc:
            skipped.append({"file":f["relative_path"],"reason":str(exc)}); continue
        raw.extend(found); analyzed.append(f["relative_path"])
    errors=aggregate_errors(raw)
    gaps=classify_errors(errors,_docs(scan["documentation_files"])+_source_comment_docs(scan))
    issues=[]
    if provenance.get("repository_url"):
        try: issues,issue_stats=fetch_repository_issues_with_stats(owner,repo,max_issues=max_issues)
        except GitHubAPIError as exc:
            issue_stats={"status":"error","reason":str(exc),"total_api_records":None,"actual_issues":None,
                         "pull_requests_excluded":None,"duplicates_removed":None,"duplicate_issues":None,
                         "failed_requests":1,"pages_fetched":None,"rate_limit_remaining":None}
            warnings.append(f"GitHub issues unavailable: {exc}")
    else:
        issue_stats={"status":"not_requested","reason":"Local repository analysis has no GitHub issue endpoint.",
                     "total_api_records":None,"actual_issues":None,"pull_requests_excluded":None,
                     "duplicates_removed":None,"pages_fetched":None,"rate_limit_remaining":None}
    for e in gaps: e["related_issues"]=match_issues_to_gap(e,issues)
    relevant_by_id={}
    for e in gaps:
        for issue in e["related_issues"]: relevant_by_id[str(issue.get("id") or issue.get("url") or issue.get("number"))]=issue
    relevant_issues=list(relevant_by_id.values())
    issue_stats["issues_fetched"]=len(issues) if issue_stats["status"]=="ok" else None
    issue_stats["relevant_issues"]=len(relevant_issues)
    issue_stats["unrelated_issues_filtered"]=max(0,len(issues)-len(relevant_issues)) if issue_stats["status"]=="ok" else None
    frequency=rank_by_frequency(gaps); severity=rank_by_severity(gaps); demand=rank_by_demand(gaps)
    ranking={ (e.get("language"),e.get("type"),e.get("exception_name")): e for e in demand }
    for e in gaps:
        ranked=ranking[(e.get("language"),e.get("type"),e.get("exception_name"))]
        e.update({k:v for k,v in ranked.items() if k in {"demand_score","demand_rank","score_breakdown","score_factors","scoring_weights"}})
        e["frequency_rank"]=next((x["frequency_rank"] for x in frequency if x["error_id"]==e["error_id"]),None)
        severity_item=next((x for x in severity if x["error_id"]==e["error_id"]),{})
        e["severity_rank"]=severity_item.get("severity_rank")
        e["severity_score"]=severity_item.get("severity_score",0)
        e["severity_evidence"]=severity_item.get("severity_evidence",[])
    generated=[]
    for e in gaps:
        e["documentation_improvement_suggestion"]=(f"Document the conditions and expected handling for {e.get('exception_name')} at {e.get('files', ['source'])[0]}.")
        e["demand_evidence_status"]="supported_by_relevant_issues" if e.get("related_issues") else "insufficient_github_issue_evidence"
        e["demand_explanation"]=("Developer-demand score uses relevant issue matches." if e.get("related_issues") else "Insufficient GitHub issue evidence for developer-demand scoring.")
    from src.reporting.report_generator import to_json_report,to_markdown_report
    report={"repository":{"name":repository.get("full_name",root.name),"url":provenance.get("repository_url"),"local_path":str(root),
              "languages":scan["languages"],"file_count":len(scan["source_files"]),"files_analyzed":len(analyzed),
              "unsupported_file_types":scan["unsupported_file_types"]},
            "repository_metadata":repository,"supported_languages":scan["languages"],"files_analyzed":analyzed,
            "unsupported_file_types":scan["unsupported_file_types"],"unsupported_files":scan["unsupported_files"],"errors":gaps,"gaps":gaps,
            "unsupported_languages":scan["unsupported_languages"],
            "error_count":len(gaps),"error_categories":{k:sum(x["category"]==k for x in gaps) for k in sorted({x["category"] for x in gaps})},
            "errors_by_language":{k:sum(x["language"]==k for x in gaps) for k in sorted({x["language"] for x in gaps})},
            "errors_by_file":{k:sum(any(loc.get("file")==k for loc in x.get("locations",[])) for x in gaps) for k in sorted({loc.get("file") for x in gaps for loc in x.get("locations",[])})},
            "documentation_status_counts":{s:sum(x["documentation_status"]==s for x in gaps) for s in ("documented","undocumented","uncertain")},
            "prioritization":{"frequency":frequency,"severity":severity,"developer_demand":demand,
              "by_documentation_status":{status:[e for e in gaps if e["documentation_status"]==status] for status in ("documented","undocumented","uncertain")}},
            "issues_fetched":issue_stats.get("issues_fetched"),"all_fetched_issues":issues,"relevant_issues":relevant_issues,
            "github_issue_stats":issue_stats,"generated_documentation":generated,"warnings":warnings,
            "limitations":["Static patterns are conservative and do not perform type resolution or control-flow analysis.","Non-Python language parsing uses lexical patterns; absence of a finding is not proof of absence.","Issue text matching is a heuristic and does not prove developer demand."],
            "provenance":provenance,"analysis_limits":limits or DEFAULT_LIMITS}
    out=Path(output_dir); out.mkdir(parents=True,exist_ok=True)
    (out/"erroratlas-report.json").write_text(to_json_report(report),encoding="utf-8")
    (out/"erroratlas-report.md").write_text(to_markdown_report(report),encoding="utf-8")
    return report
