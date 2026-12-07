from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from app.integrations.github_source import parse_github_url


def utcnow() -> datetime:
    return datetime.now(UTC)


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    APPROVED = "approved"
    TESTING = "testing"
    PUBLISHING = "publishing"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class RepositoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    clone_url: str
    default_branch: str = "main"

    @field_validator("clone_url")
    @classmethod
    def validate_github_repository(cls, value: str) -> str:
        repository = parse_github_url(value)
        return f"https://github.com/{repository}"


class Repository(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    clone_url: str
    default_branch: str = "main"
    indexed: bool = False
    index_status: str = "pending"
    index_error: str | None = None
    indexed_commit_sha: str | None = None
    indexed_file_count: int = 0
    indexed_chunk_count: int = 0
    created_at: datetime = Field(default_factory=utcnow)


class CodeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    limit: int = Field(default=8, ge=1, le=20)


class TaskCreate(BaseModel):
    repository_id: str
    description: str = Field(min_length=8, max_length=8000)
    base_branch: str | None = None
    auto_test: bool = True
    auto_repair: bool = True


class Task(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    repository_id: str
    description: str
    base_branch: str = "main"
    base_commit_sha: str | None = None
    auto_test: bool = True
    auto_repair: bool = True
    status: TaskStatus = TaskStatus.QUEUED
    plan: dict[str, Any] = Field(default_factory=dict)
    diff: str = ""
    patch_files: list[dict[str, str]] = Field(default_factory=list)
    review: dict[str, Any] = Field(default_factory=dict)
    review_approved: bool = False
    approval_comment: str | None = None
    approved_at: datetime | None = None
    revision_count: int = 0
    repair_attempts: int = 0
    retrieved_paths: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    test_result: dict[str, Any] = Field(default_factory=dict)
    usage_metrics: dict[str, Any] = Field(default_factory=dict)
    pull_request_url: str | None = None
    pull_request_number: int | None = None
    pull_request_branch: str | None = None
    pull_request_commit_sha: str | None = None
    pull_request_state: str | None = None
    pull_request_review_state: str | None = None
    pull_request_checks_state: str | None = None
    pull_request_branch_protection_state: str | None = None
    artifact_ids: list[str] = Field(default_factory=list)
    publish_error: str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ApprovalRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class TaskEvent(BaseModel):
    step: str
    status: str
    message: str
    timestamp: datetime = Field(default_factory=utcnow)
