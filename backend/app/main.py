"""FastAPI service exposing ErrorAtlas analysis and repository history."""
from __future__ import annotations

import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

from backend.app import database
from backend.app.schemas import GitHubIssuesRequest, RepositoryAnalysisRequest
from src.analysis_engine import analyze_target
from src.github.api_client import GitHubAPIError, diagnose_github_connection
from src.github.issues import fetch_repository_issues_with_stats
from src.github.repository import InvalidRepositoryURLError, parse_repository_url
from src.github.repo_clone import RepositoryCloneError

logger = logging.getLogger("erroratlas.api")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
@asynccontextmanager
async def lifespan(_app):
    database.initialize_database()
    yield

app = FastAPI(title="ErrorAtlas API", version="1.0.0", description="Repository error analysis and GitHub issue diagnostics.", lifespan=lifespan)
app.add_middleware(CORSMiddleware,
    allow_origins=[origin.strip().rstrip("/") for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://erroratlas.vercel.app",
    ).split(",") if origin.strip()],
    allow_credentials=True, allow_methods=["GET", "POST"], allow_headers=["*"])

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "ErrorAtlas API"}

@app.get("/api/github/test")
def github_connection_test():
    diagnostic = diagnose_github_connection()
    diagnostic["status"] = "ok" if diagnostic["github_reachable"] else "error"
    diagnostic["authenticated"] = diagnostic["authentication_status"] == "authenticated"
    diagnostic["rate_limit"] = {
        "limit": diagnostic["rate_limit_limit"],
        "remaining": diagnostic["rate_limit_remaining"],
        "reset": diagnostic["rate_limit_reset"],
    }
    diagnostic["message"] = (
        "GitHub API connection succeeded." if diagnostic["github_reachable"] and diagnostic["authenticated"]
        else "GitHub API connection succeeded without authentication; unauthenticated rate limits apply."
        if diagnostic["github_reachable"]
        else f"GitHub API connection failed: {diagnostic['failure_reason']}"
    )
    if not diagnostic["github_reachable"]:
        raise HTTPException(status_code=502, detail={
            "status": "error", "message": diagnostic["message"],
            "authenticated": diagnostic["authenticated"], "diagnostics": diagnostic,
        })
    return diagnostic


@app.get("/api/github/diagnostics")
def github_diagnostics():
    """Report backend, DNS, GitHub HTTP, auth, rate-limit, and latency status safely."""
    return diagnose_github_connection()

@app.post("/api/github/issues")
def github_issues(request: GitHubIssuesRequest):
    repo = None
    try:
        repo = parse_repository_url(request.repository_url)
        issues, stats = fetch_repository_issues_with_stats(repo["owner"], repo["repo"], request.max_issues)
    except InvalidRepositoryURLError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GitHubAPIError as exc:
        logger.warning("Issue fetch failed repository=%s message=%s", repo["normalized_url"] if repo else "invalid", exc)
        return JSONResponse(status_code=502, content={"repository": repo["normalized_url"] if repo else None,
            "stats": {"status": "error", "reason": str(exc), "failed_requests": 1,
                      "total_api_records": None, "total_fetched_records": None,"actual_issues": None,
                      "pull_requests_excluded": None,"relevant_issues": None,
                      "duplicates_removed": None,"duplicate_issues": None,"unrelated_issues_filtered": None},
            "issues": [], "errors": [str(exc)]})
    stats["relevant_issues"] = None
    stats["unrelated_issues_filtered"] = None
    return {"repository": repo["normalized_url"], "stats": stats, "issues": issues, "errors": []}

@app.post("/api/repositories/analyze")
def analyze_repository(request: RepositoryAnalysisRequest):
    try:
        repo = parse_repository_url(request.repository_url)
    except InvalidRepositoryURLError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        result = analyze_target(repo["normalized_url"], output_dir=Path("reports/api"), max_issues=request.max_issues)
    except RepositoryCloneError as exc:
        logger.exception("Repository source retrieval failed repository=%s", repo["normalized_url"])
        raise HTTPException(status_code=502, detail=f"Repository source retrieval failed: {exc}") from exc
    except (GitHubAPIError, OSError, ValueError) as exc:
        logger.exception("Repository analysis failed repository=%s", repo["normalized_url"])
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    analysis_id = str(uuid.uuid4())
    analyzed_at = datetime.now(timezone.utc).isoformat()
    result["analysis_id"] = analysis_id
    result["analyzed_at"] = analyzed_at
    try:
        database.save_analysis(analysis_id, repo["normalized_url"], result.get("repository", {}).get("name", repo["repo"]),
            analyzed_at, json.dumps(result, ensure_ascii=False, default=str))
    except (OSError, ValueError) as exc:
        logger.exception("Could not persist analysis repository=%s", repo["normalized_url"])
        raise HTTPException(status_code=500, detail="Analysis completed but could not be saved.") from exc
    return result

@app.get("/api/repositories")
def repositories():
    return {"repositories": database.list_analyses()}

@app.get("/api/repositories/{repository_id}")
def repository_detail(repository_id: str):
    result = database.get_analysis(repository_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Analysis was not found.")
    return result

def _collect_errors(status: str | None = None, limit: int = 200):
    found=[]
    for item in database.list_analyses():
        result=database.get_analysis(item["id"])
        for error in result.get("errors", []):
            if status is None or error.get("documentation_status") == status:
                found.append({**error, "repository": result.get("repository", {}).get("name"), "analysis_id": item["id"]})
    return {"errors": found[:limit], "count": min(len(found), limit)}

@app.get("/api/errors/undocumented")
def undocumented_errors(limit: int = Query(default=200, ge=1, le=1000)):
    return _collect_errors(status="undocumented", limit=limit)

@app.get("/api/errors")
def errors(language: str | None = None, status: str | None = None, limit: int = Query(default=200, ge=1, le=1000)):
    if status and status not in {"documented", "undocumented", "uncertain"}:
        raise HTTPException(status_code=422, detail="Invalid documentation status filter.")
    found = _collect_errors(status=status, limit=1000)["errors"]
    if language:
        found = [item for item in found if item.get("language", "").casefold() == language.casefold()]
    return {"errors": found[:limit], "count": min(len(found), limit)}

@app.get("/api/errors/{error_id}")
def error_detail(error_id: str):
    for analysis in database.list_analyses():
        result = database.get_analysis(analysis["id"])
        for error in result.get("errors", []):
            if error.get("error_id") == error_id:
                return error
    raise HTTPException(status_code=404, detail="Error finding was not found.")

@app.get("/api/languages")
def languages():
    counts={}
    for item in database.list_analyses():
        result=database.get_analysis(item["id"])
        for language in result.get("repository", {}).get("languages", []):
            counts[language]=counts.get(language,0)+1
    return {"languages":[{"language":key,"repository_count":value} for key,value in sorted(counts.items())]}

@app.get("/api/dashboard/overview")
def dashboard_overview():
    analyses=[database.get_analysis(item["id"]) for item in database.list_analyses()]
    analyses=[item for item in analyses if item is not None]
    all_errors=[error for item in analyses for error in item.get("errors", [])]
    statuses={name:sum(error.get("documentation_status")==name for error in all_errors)
              for name in ("documented","undocumented","uncertain")}
    high_severity=sum(float(error.get("severity_score") or 0)>=0.8 for error in all_errors)
    priority_distribution={"high":0,"medium":0,"low":0,"unscored":0}
    for error in all_errors:
        score=float(error.get("severity_score") or 0)
        bucket="high" if score>=0.8 else "medium" if score>=0.5 else "low" if score>0 else "unscored"
        priority_distribution[bucket]+=1
    languages={}
    for item in analyses:
        for lang in item.get("repository", {}).get("languages", []):
            languages[lang]=languages.get(lang,0)+1
    return {"repositories_analyzed":len(analyses),
            "source_files_scanned":sum(item.get("repository",{}).get("files_analyzed",0) for item in analyses),
            "detected_errors":len(all_errors),"documentation_status":statuses,"supported_languages":languages,
            "unsupported_languages":sorted({lang for item in analyses for lang in item.get("unsupported_languages", [])}),
            "high_priority_errors":high_severity,"priority_distribution":priority_distribution,
            "github_actual_issues":sum(item.get("github_issue_stats",{}).get("unique_actual_issues") or 0 for item in analyses),
            "github_relevant_issues":sum(item.get("github_issue_stats",{}).get("relevant_issues") or 0 for item in analyses),
            "latest_analyses":[{"analysis_id":item.get("analysis_id"),"repository":item.get("repository",{}).get("name"),
                                "analyzed_at":item.get("analyzed_at")} for item in analyses[:8]],
            "latest_errors":all_errors[-10:][::-1]}

@app.get("/api/ml/status")
def ml_status():
    from src.ml.documentation_similarity import availability
    return {**availability(), "trained_classifier": False,
            "training_status": "No verified labeled dataset is present; supervised classification is not trained.",
            "evaluation_metrics": None}
