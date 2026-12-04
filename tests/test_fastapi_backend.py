import asyncio
import pytest
import httpx

from backend.app import database
from backend.app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", tmp_path / "api.sqlite3")
    database.initialize_database()
    yield ApiTestClient()

class ApiTestClient:
    """Synchronous test facade over HTTPX ASGI transport without TestClient coupling."""
    def request(self, method, path, **kwargs):
        async def make_request():
            transport=httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport,base_url="http://testserver") as client:
                return await client.request(method,path,**kwargs)
        return asyncio.run(make_request())
    def get(self,path,**kwargs): return self.request("GET",path,**kwargs)
    def post(self,path,**kwargs): return self.request("POST",path,**kwargs)


def test_health_and_swagger_routes(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/docs").status_code == 200


def test_cors_allows_deployed_vercel_origin(client):
    response=client.request("OPTIONS","/api/repositories/analyze",headers={
        "Origin":"https://erroratlas.vercel.app",
        "Access-Control-Request-Method":"POST",
    })
    assert response.status_code==200
    assert response.headers["access-control-allow-origin"]=="https://erroratlas.vercel.app"


def test_github_issue_endpoint_validates_repository_url(client):
    response=client.post("/api/github/issues",json={"repository_url":"https://example.com/x/y"})
    assert response.status_code==422


def test_github_issue_endpoint_returns_fetch_stats(client,monkeypatch):
    issue={"id":9,"number":1,"title":"ValueError report","body":"","url":"https://github.com/o/r/issues/1","labels":[]}
    monkeypatch.setattr("backend.app.main.fetch_repository_issues_with_stats",lambda *a:( [issue], {
        "status":"ok","total_api_records":1,"actual_issues":1,"pull_requests_excluded":0,
        "duplicates_removed":0,"pages_fetched":1,"rate_limit_remaining":"50","reason":None}))
    response=client.post("/api/github/issues",json={"repository_url":"https://github.com/o/r.git"})
    assert response.status_code==200
    body=response.json()
    assert body["repository"]=="https://github.com/o/r"
    assert body["stats"]["actual_issues"]==1
    assert body["issues"][0]["id"]==9
    assert body["stats"]["relevant_issues"] is None


def test_github_issue_api_failure_is_structured_not_empty_success(client,monkeypatch):
    from src.github.api_client import GitHubAPIError
    def fail(*args): raise GitHubAPIError("API rate limit exceeded")
    monkeypatch.setattr("backend.app.main.fetch_repository_issues_with_stats",fail)
    response=client.post("/api/github/issues",json={"repository_url":"https://github.com/o/r"})
    assert response.status_code==502
    assert response.json()["stats"]["status"]=="error"
    assert response.json()["stats"]["failed_requests"]==1
    assert "rate limit" in response.json()["errors"][0]


def test_github_connection_does_not_expose_token(client,monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN","test-secret-value")
    diagnostic={"backend_status":"ok","github_reachable":True,"dns_resolved":True,"dns_addresses":2,
        "http_status":200,"authentication_status":"authenticated","token_configured":True,
        "rate_limit_limit":5000,"rate_limit_remaining":4999,"rate_limit_reset":123,
        "response_time_ms":12.4,"failure_reason":None}
    monkeypatch.setattr("backend.app.main.diagnose_github_connection",lambda:diagnostic.copy())
    response=client.get("/api/github/test")
    assert response.status_code==200
    assert response.json()["authenticated"] is True
    assert "test-secret-value" not in response.text
    assert response.json()["rate_limit"]["remaining"]==4999


def test_github_diagnostics_reports_network_failure_without_token(client,monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN",raising=False)
    diagnostic={"backend_status":"ok","github_reachable":False,"dns_resolved":True,"dns_addresses":2,
        "http_status":None,"authentication_status":"not_configured","token_configured":False,
        "rate_limit_remaining":None,"response_time_ms":7.1,"failure_reason":"Proxy connection failed."}
    monkeypatch.setattr("backend.app.main.diagnose_github_connection",lambda:diagnostic.copy())
    response=client.get("/api/github/diagnostics")
    assert response.status_code==200
    assert response.json()["dns_resolved"] is True
    assert response.json()["failure_reason"]=="Proxy connection failed."
    assert "test-secret-value" not in response.text


def test_analysis_is_persisted_and_dashboard_uses_real_record(client,monkeypatch):
    sample={"repository":{"name":"o/r","languages":["go"],"files_analyzed":2},
        "supported_languages":["go"],"errors":[{"error_id":"e-1","language":"go","documentation_status":"undocumented","severity_score":0.9}],
        "error_count":1,"github_issue_stats":{"status":"ok","unique_actual_issues":4,"relevant_issues":1}}
    monkeypatch.setattr("backend.app.main.analyze_target",lambda *args,**kwargs:sample.copy())
    response=client.post("/api/repositories/analyze",json={"repository_url":"https://github.com/o/r"})
    assert response.status_code==200
    analysis_id=response.json()["analysis_id"]
    assert client.get(f"/api/repositories/{analysis_id}").status_code==200
    overview=client.get("/api/dashboard/overview").json()
    assert overview["repositories_analyzed"]==1
    assert overview["source_files_scanned"]==2
    assert overview["documentation_status"]["undocumented"]==1
    assert overview["high_priority_errors"]==1
    assert overview["priority_distribution"]["high"]==1
    assert overview["github_actual_issues"]==4
    assert client.get("/api/errors/undocumented").json()["count"]==1


def test_analysis_reports_source_clone_failure_as_repository_stage(client,monkeypatch):
    from src.github.repo_clone import RepositoryCloneError
    def fail(*args,**kwargs): raise RepositoryCloneError("Git command failed (clone, exit 128): network unreachable")
    monkeypatch.setattr("backend.app.main.analyze_target",fail)
    response=client.post("/api/repositories/analyze",json={"repository_url":"https://github.com/o/r"})
    assert response.status_code==502
    assert "Repository source retrieval failed" in response.json()["detail"]


def test_analysis_reports_missing_github_metadata_as_http_error(client,monkeypatch):
    monkeypatch.setattr("src.analysis_engine.fetch_repository_metadata",lambda *args:None)
    response=client.post("/api/repositories/analyze",json={"repository_url":"https://github.com/o/r"})
    assert response.status_code==502
    assert "missing or invalid repository metadata" in response.json()["detail"]


def test_root_entrypoint_reexports_api_without_loading_streamlit(monkeypatch):
    import importlib
    import sys

    monkeypatch.delitem(sys.modules,"streamlit",raising=False)
    sys.modules.pop("main",None)
    module=importlib.import_module("main")
    assert module.app is app
    assert callable(module.run_dashboard)
    assert "streamlit" not in sys.modules


def test_ml_status_is_transparent_about_untrained_classifier(client):
    response=client.get("/api/ml/status")
    assert response.status_code==200
    assert response.json()["trained_classifier"] is False
    assert response.json()["evaluation_metrics"] is None
