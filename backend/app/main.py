import asyncio
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.graph import run_task_graph
from app.core.config import settings
from app.db import get_session
from app.db_models import CodeFileRecord
from app.integrations.github import GitHubService
from app.integrations.github_source import GitHubRepositorySource, parse_github_url
from app.models import (
    ApprovalRequest,
    CodeSearchRequest,
    Repository,
    RepositoryCreate,
    Task,
    TaskCreate,
    TaskStatus,
    utcnow,
)
from app.rag.index_tasks import run_repository_index
from app.rag.search import search_repository
from app.sandbox.runner import SandboxRunner
from app.sandbox.workspace import build_task_workspace
from app.store import repositories, tasks

app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="Human-supervised AI coding agent API",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "service": "devpilot-api",
        "sandbox_enabled": settings.sandbox_enabled,
    }


@app.post("/api/v1/repositories", response_model=Repository, status_code=201)
def create_repository(payload: RepositoryCreate) -> Repository:
    repository = Repository(**payload.model_dump())
    repositories[repository.id] = repository
    return repository


def _index_repository_background(repository_id: str, clone_url: str, branch: str) -> None:
    repository = repositories.get(repository_id)
    if repository is None:
        return
    repository.index_status = "indexing"
    try:
        result = run_repository_index(repository_id, clone_url, branch)
        repository.index_status = "indexed"
        repository.indexed = True
        repository.index_error = None
        repository.indexed_commit_sha = result["commit_sha"]
        repository.indexed_file_count = result["files_seen"]
        repository.indexed_chunk_count = result["indexed_chunks_total"]
    except Exception as exc:
        repository.index_status = "failed"
        repository.index_error = str(exc)[:2000]


@app.post("/api/v1/repositories/{repository_id}/index", status_code=202)
def index_repository(repository_id: str, background_tasks: BackgroundTasks) -> dict[str, str]:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    if repository.index_status in {"queued", "indexing"}:
        raise HTTPException(status_code=409, detail="Repository indexing is already running")
    repository.index_status = "queued"
    repository.index_error = None
    background_tasks.add_task(
        _index_repository_background,
        repository.id,
        repository.clone_url,
        repository.default_branch,
    )
    return {"repository_id": repository_id, "status": "queued"}


@app.get("/api/v1/repositories/{repository_id}/index")
def repository_index_status(repository_id: str) -> dict:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {
        "repository_id": repository_id,
        "status": repository.index_status,
        "indexed_commit_sha": repository.indexed_commit_sha,
        "indexed_file_count": repository.indexed_file_count,
        "indexed_chunk_count": repository.indexed_chunk_count,
        "error": repository.index_error,
    }


@app.get("/api/v1/repositories/{repository_id}/structure")
def repository_structure(repository_id: str) -> dict:
    if repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        repo_uuid = UUID(repository_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Repository not found") from exc
    session = get_session()
    try:
        files = session.scalars(
            select(CodeFileRecord)
            .where(CodeFileRecord.repository_id == repo_uuid)
            .order_by(CodeFileRecord.path)
        ).all()
        return {
            "repository_id": repository_id,
            "files": [
                {"path": item.path, "language": item.language, "checksum": item.checksum}
                for item in files
            ],
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Repository index database is unavailable") from exc
    finally:
        session.close()


@app.post("/api/v1/repositories/{repository_id}/search")
def search_repository_code(repository_id: str, payload: CodeSearchRequest) -> dict:
    if repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    repository = repositories[repository_id]
    if repository.index_status != "indexed":
        raise HTTPException(status_code=409, detail="Repository must be indexed before code search")
    try:
        results = search_repository(repository_id, payload.query, payload.limit)
        return {"repository_id": repository_id, "query": payload.query, "results": results}
    except (RuntimeError, SQLAlchemyError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/v1/tasks", response_model=Task, status_code=202)
def create_task(payload: TaskCreate) -> Task:
    if payload.repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    task = Task(
        repository_id=payload.repository_id,
        description=payload.description,
        base_branch=payload.base_branch or repositories[payload.repository_id].default_branch,
        auto_test=payload.auto_test,
        create_pr=payload.create_pr,
    )
    tasks[task.id] = task
    task.events.append({"step": "queued", "status": "completed", "message": "Task accepted"})
    return task


@app.get("/api/v1/tasks/{task_id}", response_model=Task)
def get_task(task_id: str) -> Task:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.get("/api/v1/tasks/{task_id}/plan")
def get_plan(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task_id, "plan": task.plan}


@app.get("/api/v1/tasks/{task_id}/diff")
def get_diff(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task_id,
        "base_commit_sha": task.base_commit_sha,
        "plan": task.plan,
        "diff": task.diff,
        "patch_files": task.patch_files,
        "review": task.review,
        "review_approved": task.review_approved,
        "approval_comment": task.approval_comment,
        "approved_at": task.approved_at,
        "revision_count": task.revision_count,
        "retrieved_paths": task.retrieved_paths,
        "errors": task.errors,
        "test_result": task.test_result,
        "pull_request_url": task.pull_request_url,
        "pull_request_number": task.pull_request_number,
        "pull_request_branch": task.pull_request_branch,
        "pull_request_commit_sha": task.pull_request_commit_sha,
        "publish_error": task.publish_error,
    }


@app.get("/api/v1/tasks/{task_id}/events")
async def task_events(task_id: str) -> StreamingResponse:
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    async def stream() -> AsyncIterator[str]:
        last = 0
        while True:
            current = tasks.get(task_id)
            if current is None:
                break
            while last < len(current.events):
                event = current.events[last]
                yield f"event: agent_status\ndata: {json.dumps(event, default=str)}\n\n"
                last += 1
            if current.status in {
                TaskStatus.APPROVED,
                TaskStatus.COMPLETED,
                TaskStatus.FAILED,
                TaskStatus.REJECTED,
            }:
                break
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/v1/tasks/{task_id}/run")
def run_task(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.QUEUED:
        raise HTTPException(status_code=409, detail="Task is not queued")

    repository = repositories.get(task.repository_id)
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    if repository.index_status != "indexed" or not repository.indexed_commit_sha:
        raise HTTPException(
            status_code=409,
            detail="Index this repository successfully before running the coding agent",
        )
    if task.base_branch != repository.default_branch:
        raise HTTPException(
            status_code=409,
            detail="This MVP only runs tasks on the repository's indexed default branch",
        )

    task.status = TaskStatus.RUNNING
    task.base_commit_sha = repository.indexed_commit_sha
    task.events.append({
        "step": "workflow",
        "status": "started",
        "message": "Starting repository-grounded coding workflow",
    })
    result = run_task_graph(
        task=task.description,
        repository_id=repository.id,
        clone_url=repository.clone_url,
        branch=task.base_branch,
        indexed_commit_sha=repository.indexed_commit_sha,
        task_id=task.id,
    )
    task.plan = result.get("plan", {})
    task.diff = result.get("diff", "")
    task.patch_files = result.get("changes", [])
    task.review = result.get("review", {})
    task.review_approved = bool(result.get("review_approved"))
    task.revision_count = int(result.get("revision_count", 0))
    task.retrieved_paths = result.get("retrieved_paths", [])
    task.errors = result.get("errors", [])

    if task.errors or not task.diff.strip() or not task.review_approved:
        task.status = TaskStatus.FAILED
        task.events.append({
            "step": "workflow",
            "status": "failed",
            "message": "No patch passed validation and AI review; no approval or write action is available.",
            "errors": task.errors,
            "review": task.review,
        })
        return {
            "task_id": task_id,
            "status": task.status,
            "plan": task.plan,
            "errors": task.errors,
            "review": task.review,
        }

    task.status = TaskStatus.WAITING_APPROVAL
    task.events.append({
        "step": "human_approval",
        "status": "required",
        "message": "Patch passed validation and AI review. Human approval is required.",
    })
    return {
        "task_id": task_id,
        "status": task.status,
        "plan": task.plan,
        "review": task.review,
        "revision_count": task.revision_count,
        "retrieved_paths": task.retrieved_paths,
    }


@app.post("/api/v1/tasks/{task_id}/approve")
def approve_task(task_id: str, payload: ApprovalRequest) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if (
        task.status != TaskStatus.WAITING_APPROVAL
        or not task.diff.strip()
        or not task.review_approved
        or not task.patch_files
    ):
        raise HTTPException(
            status_code=409,
            detail="Task has no validated, AI-reviewed patch awaiting approval",
        )
    task.approval_comment = payload.comment or "Approved by user"
    task.approved_at = utcnow()
    task.events.append({
        "step": "human_approval",
        "status": "approved",
        "message": task.approval_comment,
    })
    task.status = TaskStatus.APPROVED
    task.updated_at = utcnow()
    return {
        "task_id": task_id,
        "status": "approved",
        "note": "Patch approved. The next step applies it only inside a disposable, network-disabled test container.",
    }


@app.post("/api/v1/tasks/{task_id}/execute")
def execute_approved_task(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if (
        task.status != TaskStatus.APPROVED
        or task.approved_at is None
        or not task.review_approved
        or not task.diff.strip()
        or not task.patch_files
    ):
        raise HTTPException(status_code=409, detail="Only a human-approved, AI-reviewed patch can be executed")
    if not task.auto_test:
        raise HTTPException(status_code=409, detail="Sandbox test execution is disabled for this task")
    if not settings.sandbox_enabled:
        raise HTTPException(
            status_code=503,
            detail="Sandbox is disabled. Configure the Docker sandbox override and set SANDBOX_ENABLED=true.",
        )
    repository = repositories.get(task.repository_id)
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    if not task.base_commit_sha:
        raise HTTPException(status_code=409, detail="Task has no pinned base commit")

    task.status = TaskStatus.TESTING
    task.updated_at = utcnow()
    task.events.append({
        "step": "sandbox",
        "status": "started",
        "message": "Rebuilding the approved commit snapshot and running Python tests in an isolated container",
    })
    try:
        source = GitHubRepositorySource(token=settings.github_token)
        try:
            workspace = build_task_workspace(
                repository_url=repository.clone_url,
                branch=task.base_branch,
                base_commit_sha=task.base_commit_sha,
                retrieved_paths=task.retrieved_paths,
                diff=task.diff,
                patch_files=task.patch_files,
                source=source,
            )
        finally:
            source.close()
        test_result = SandboxRunner().run_tests(workspace)
        task.test_result = test_result.as_dict()
        task.updated_at = utcnow()
        if test_result.passed:
            task.status = TaskStatus.COMPLETED
            task.events.append({
                "step": "sandbox",
                "status": "passed",
                "message": f"Sandbox tests passed in {test_result.duration_seconds:.2f}s",
                "test_result": task.test_result,
            })
        else:
            task.status = TaskStatus.FAILED
            task.errors.append(
                f"Sandbox tests failed (exit code {test_result.exit_code}; timed_out={test_result.timed_out})"
            )
            task.events.append({
                "step": "sandbox",
                "status": "failed",
                "message": "The sandbox tests did not pass. No GitHub branch or Pull Request was created.",
                "test_result": task.test_result,
            })
    except Exception as exc:
        task.status = TaskStatus.FAILED
        task.errors.append(f"Sandbox execution failed: {str(exc)[:1200]}")
        task.updated_at = utcnow()
        task.events.append({
            "step": "sandbox",
            "status": "failed",
            "message": "Sandbox execution failed. No GitHub write was attempted.",
            "errors": task.errors,
        })

    return {
        "task_id": task_id,
        "status": task.status,
        "test_result": task.test_result,
        "errors": task.errors,
        "pull_request_url": task.pull_request_url,
    }


@app.post("/api/v1/tasks/{task_id}/publish")
def publish_tested_task(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if (
        task.status != TaskStatus.COMPLETED
        or task.approved_at is None
        or not task.review_approved
        or not task.test_result.get("passed")
    ):
        raise HTTPException(status_code=409, detail="Only an approved patch with passing sandbox tests can be published")
    if task.pull_request_url:
        return {
            "task_id": task_id,
            "status": "completed",
            "pull_request_url": task.pull_request_url,
            "branch": task.pull_request_branch,
        }

    repository = repositories.get(task.repository_id)
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        repository_name = parse_github_url(repository.clone_url)
        changes = {item["path"]: item["content"] for item in task.patch_files}
        plan_steps = task.plan.get("steps", [])
        plan_lines = "\n".join(f"- {step}" for step in plan_steps)
        body = (
            "## DevPilot change summary\n\n"
            f"{task.plan.get('objective', task.description)}\n\n"
            f"{plan_lines}\n\n"
            "## Validation\n\n"
            "- Human approval recorded before execution\n"
            "- Patch provenance revalidated against the pinned base commit\n"
            "- Python tests passed in a disposable container with network disabled\n\n"
            f"Base commit: {task.base_commit_sha}\n\n"
            "This is a draft Pull Request for final maintainer review."
        )
        task.status = TaskStatus.PUBLISHING
        task.publish_error = None
        task.events.append({
            "step": "github_publish",
            "status": "started",
            "message": "Creating a task branch and draft Pull Request from the tested commit",
        })
        writer = GitHubService(token=settings.github_token)
        try:
            result = writer.publish_changes(
                repository=repository_name,
                base_branch=task.base_branch,
                base_commit_sha=task.base_commit_sha or "",
                task_id=task.id,
                title=f"DevPilot: {task.description[:180]}",
                body=body,
                changes=changes,
            )
        finally:
            writer.close()
        task.pull_request_url = result.pull_request_url
        task.pull_request_number = result.pull_request_number
        task.pull_request_branch = result.branch
        task.pull_request_commit_sha = result.commit_sha
        task.status = TaskStatus.COMPLETED
        task.updated_at = utcnow()
        task.events.append({
            "step": "github_publish",
            "status": "completed",
            "message": f"Draft Pull Request #{result.pull_request_number} created",
            "pull_request_url": result.pull_request_url,
        })
        return {
            "task_id": task_id,
            "status": "completed",
            "pull_request_url": result.pull_request_url,
            "pull_request_number": result.pull_request_number,
            "branch": result.branch,
            "commit_sha": result.commit_sha,
        }
    except Exception as exc:
        task.status = TaskStatus.COMPLETED
        task.publish_error = str(exc)[:1200]
        task.updated_at = utcnow()
        task.events.append({
            "step": "github_publish",
            "status": "failed",
            "message": "Tests remain passed, but publishing the draft Pull Request failed.",
            "errors": [task.publish_error],
        })
        raise HTTPException(status_code=502, detail=task.publish_error) from exc


@app.post("/api/v1/tasks/{task_id}/reject")
def reject_task(task_id: str, payload: ApprovalRequest) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.WAITING_APPROVAL:
        raise HTTPException(status_code=409, detail="Task is not waiting for approval")
    task.status = TaskStatus.REJECTED
    task.events.append({
        "step": "human_approval",
        "status": "rejected",
        "message": payload.comment or "Rejected by user",
    })
    task.updated_at = utcnow()
    return {"task_id": task_id, "status": "rejected"}
