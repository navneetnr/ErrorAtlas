from unittest.mock import MagicMock, patch

import pytest
import requests

from src.github.api_client import GitHubAPIError
from src.github.issues import fetch_repository_issues_with_stats, match_issues_to_gap


def response(status, records=None, headers=None, payload=None):
    r=MagicMock(); r.status_code=status; r.headers=headers or {"X-RateLimit-Remaining":"42"}
    r.json.return_value=records if payload is None else payload
    r.text=""
    return r


def test_issue_endpoint_paginates_and_counts_prs_duplicates_and_issues():
    page1=[{"id":i,"number":i,"title":f"issue {i}","html_url":f"url-{i}"} for i in range(99)]
    page1.append({"id":1000,"number":1000,"title":"pull","pull_request":{},"html_url":"pr"})
    page2=[page1[0],page1[1],{"id":101,"number":101,"title":"new issue","html_url":"url-101"}]
    session=MagicMock(); session.__enter__.return_value=session
    session.get.side_effect=[response(200,page1),response(200,page2)]
    with patch("src.github.issues.requests.Session",return_value=session):
        issues,stats=fetch_repository_issues_with_stats("psf","requests",max_issues=102)
    assert [call.args[0] for call in session.get.call_args_list]==[
        "https://api.github.com/repos/psf/requests/issues"]*2
    assert session.get.call_args_list[0].kwargs["params"]=={"state":"all","per_page":100,"page":1}
    assert session.get.call_args_list[1].kwargs["params"]["page"]==2
    assert len(issues)==100
    assert stats["total_api_records"]==103
    assert stats["actual_issues"]==102
    assert stats["pull_requests_excluded"]==1
    assert stats["duplicates_removed"]==2
    assert stats["pages_fetched"]==2
    assert stats["rate_limit_remaining"]=="42"


def test_pull_requests_are_not_counted_as_actual_issues():
    session=MagicMock(); session.__enter__.return_value=session
    session.get.return_value=response(200,[{"id":1,"pull_request":{},"title":"PR"}])
    with patch("src.github.issues.requests.Session",return_value=session):
        issues,stats=fetch_repository_issues_with_stats("a","b")
    assert issues==[]
    assert stats["total_api_records"]==1
    assert stats["actual_issues"]==0
    assert stats["pull_requests_excluded"]==1
    assert "pull requests" in stats["reason"]


def test_issue_api_errors_are_not_converted_to_empty_success():
    session=MagicMock(); session.__enter__.return_value=session
    session.get.return_value=response(403,payload={"message":"API rate limit exceeded"},headers={"X-RateLimit-Remaining":"0"})
    with patch("src.github.issues.requests.Session",return_value=session):
        with pytest.raises(GitHubAPIError,match="rate limit"):
            fetch_repository_issues_with_stats("a","b")


def test_network_timeout_is_reported():
    session=MagicMock(); session.__enter__.return_value=session
    session.get.side_effect=requests.exceptions.Timeout()
    with patch("src.github.issues.requests.Session",return_value=session):
        with pytest.raises(GitHubAPIError,match="timed out"):
            fetch_repository_issues_with_stats("a","b")


@pytest.mark.parametrize("status,payload,match", [
    (401,{"message":"Bad credentials"},"authentication failed"),
    (403,{"message":"API rate limit exceeded"},"rate limit"),
    (404,{"message":"Not Found"},"not found"),
    (422,{"message":"Validation Failed"},"validation failed"),
    (429,{"message":"Too Many Requests"},"returned 429"),
    (500,{"message":"Server Error"},"server error"),
])
def test_issue_api_http_failures_have_specific_messages(status,payload,match):
    session=MagicMock(); session.__enter__.return_value=session
    headers={"Retry-After":"12"} if status==429 else {"X-RateLimit-Remaining":"0"}
    session.get.return_value=response(status,payload=payload,headers=headers)
    with patch("src.github.issues.requests.Session",return_value=session):
        with pytest.raises(GitHubAPIError,match=match):
            fetch_repository_issues_with_stats("o","r")


def test_issue_endpoint_rejects_invalid_json_and_connection_failures():
    bad_json=response(200); bad_json.json.side_effect=ValueError("invalid")
    session=MagicMock(); session.__enter__.return_value=session; session.get.return_value=bad_json
    with patch("src.github.issues.requests.Session",return_value=session):
        with pytest.raises(GitHubAPIError,match="invalid JSON"):
            fetch_repository_issues_with_stats("o","r")
    session=MagicMock(); session.__enter__.return_value=session
    session.get.side_effect=requests.exceptions.ConnectionError("offline")
    with patch("src.github.issues.requests.Session",return_value=session):
        with pytest.raises(GitHubAPIError,match="network request failed"):
            fetch_repository_issues_with_stats("o","r")


def test_single_contextual_match_is_not_overfiltered_and_prs_are_already_absent():
    gap={"exception_name":"ValueError","functions":["parse_request"],"messages":[],"source_evidence":[]}
    issues=[{"id":1,"number":1,"title":"parse_request fails on header","body":"","url":"issue1","labels":[]}]
    matched=match_issues_to_gap(gap,issues)
    assert len(matched)==1
    assert "parse_request" in matched[0]["matched_terms"]
