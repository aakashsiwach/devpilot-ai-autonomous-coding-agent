from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    TESTING = "testing"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class RepositoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    clone_url: str
    default_branch: str = "main"


class Repository(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    clone_url: str
    default_branch: str = "main"
    indexed: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class TaskCreate(BaseModel):
    repository_id: str
    description: str = Field(min_length=8, max_length=8000)
    base_branch: str = "main"
    auto_test: bool = True
    create_pr: bool = False


class Task(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    repository_id: str
    description: str
    base_branch: str = "main"
    auto_test: bool = True
    create_pr: bool = False
    status: TaskStatus = TaskStatus.QUEUED
    plan: list[str] = Field(default_factory=list)
    diff: str = ""
    review: str = ""
    errors: list[str] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ApprovalRequest(BaseModel):
    comment: str | None = None


class TaskEvent(BaseModel):
    step: str
    status: str
    message: str
    timestamp: datetime = Field(default_factory=utcnow)
