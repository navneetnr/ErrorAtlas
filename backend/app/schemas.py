"""Validated API request shapes."""
from pydantic import BaseModel, Field

class RepositoryAnalysisRequest(BaseModel):
    repository_url: str = Field(min_length=10, max_length=500)
    max_issues: int = Field(default=300, ge=0, le=500)

class GitHubIssuesRequest(BaseModel):
    repository_url: str = Field(min_length=10, max_length=500)
    max_issues: int = Field(default=100, ge=0, le=500)
