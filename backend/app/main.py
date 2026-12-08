import asyncio
import base64
import hmac
import json
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import jwt
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.agents.graph import resume_task_graph, run_task_graph
from app.agents.repair import build_repair_instruction
from app.core.config import settings
from app.db_migrate import initialize_database
from app.db import get_session
from app.db_models import CodeFileRecord
from app.integrations.github import GitHubService
from app.integrations.github_app import get_github_token
from app.integrations.github_webhooks import router as github_webhook_router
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
from app.sandbox.remote import RemoteSandboxRunner
from app.security import router as auth_router, token_from_request, verify_access_token
from app.rate_limit import allow_request
from app.persistence import (
    aggregate_metrics,
    grant_repository,
    list_task_artifacts,
    load_repository,
    load_task,
    load_task_artifact,
    persist_artifacts,
    persist_repository,
    persist_task,
    repository_role,
    restore_repositories,
    restore_tasks,
    task_repository_id,
)
from app.sandbox.workspace import build_task_workspace
from app.store import repositories, tasks
from app.worker.jobs import (
    enqueue_execution_job,
    get_execution_job_for_repository,
    get_execution_job_for_task,
)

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
app.include_router(auth_router)
app.include_router(github_webhook_router)


@app.on_event("startup")
def initialize_runtime() -> None:
    if settings.persistence_enabled:
        if settings.auto_migrate:
            initialize_database()
        repositories.update(restore_repositories())
        tasks.update(restore_tasks())


@app.middleware("http")
async def enforce_auth_rate_limits_and_persistence(request: Request, call_next):
    path = request.url.path
    excluded = (
        path == "/api/v1/health"
        or path.startswith("/api/v1/auth/")
        or path == "/api/v1/webhooks/github"
    )
    principal = None
    if settings.persistence_enabled:
        parts_for_restore = [part for part in path.split("/") if part]
        if "repositories" in parts_for_restore:
            index = parts_for_restore.index("repositories")
            if len(parts_for_restore) > index + 1:
                repository_id = parts_for_restore[index + 1]
                restored = load_repository(repository_id)
                if restored is not None:
                    repositories[repository_id] = restored
        if "tasks" in parts_for_restore:
            index = parts_for_restore.index("tasks")
            if len(parts_for_restore) > index + 1:
                task_id = parts_for_restore[index + 1]
                # Workers update PostgreSQL independently of this API process.
                # Refresh cached objects so API replicas observe worker progress.
                restored = load_task(task_id)
                if restored is not None:
                    tasks[task_id] = restored

    if settings.auth_required and not excluded and path.startswith("/api/v1/"):
        token = token_from_request(request)
        if not token:
            return JSONResponse({"detail": "Authentication required"}, status_code=401)
        try:
            principal = verify_access_token(token)
        except (jwt.PyJWTError, ValueError):
            return JSONResponse({"detail": "Invalid or expired session"}, status_code=401)
        request.state.principal = principal
        cookie_token = request.cookies.get("devpilot_access")
        if cookie_token and request.method not in {"GET", "HEAD", "OPTIONS"}:
            csrf_cookie = request.cookies.get("devpilot_csrf", "")
            csrf_header = request.headers.get("x-devpilot-csrf", "")
            if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
                return JSONResponse({"detail": "CSRF token validation failed"}, status_code=403)

        parts = [part for part in path.split("/") if part]
        try:
            repository_id = None
            required_role = "viewer"
            if "repositories" in parts:
                index = parts.index("repositories")
                if len(parts) > index + 1 and parts[index + 1] not in {"search"}:
                    repository_id = parts[index + 1]
                    if request.method not in {"GET", "HEAD"}:
                        required_role = "developer"
            elif "tasks" in parts:
                index = parts.index("tasks")
                if len(parts) > index + 1:
                    repository_id = task_repository_id(parts[index + 1])
                    if repository_id is None:
                        return JSONResponse({"detail": "Task not found"}, status_code=404)
                    suffix = parts[index + 2] if len(parts) > index + 2 else ""
                    if suffix in {"approve", "publish", "reject"}:
                        required_role = "maintainer"
                    elif request.method not in {"GET", "HEAD"}:
                        required_role = "developer"
            if repository_id:
                role = repository_role(repository_id, str(principal["sub"]))
                ranks = {"viewer": 0, "developer": 1, "maintainer": 2, "owner": 3}
                if role is None or ranks.get(role, -1) < ranks[required_role]:
                    return JSONResponse({"detail": "Repository permission denied"}, status_code=403)
        except Exception:
            return JSONResponse({"detail": "Repository authorization service unavailable"}, status_code=503)

    if settings.rate_limit_enabled and not excluded:
        identity = str((principal or {}).get("sub") or (
            request.client.host if request.client else "unknown"
        ))
        try:
            allowed, retry_after = allow_request(identity)
        except RuntimeError:
            return JSONResponse({"detail": "Rate-limit service unavailable"}, status_code=503)
        if not allowed:
            return JSONResponse(
                {"detail": "Rate limit exceeded"},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )

    response = await call_next(request)
    if settings.persistence_enabled and request.method not in {"GET", "HEAD", "OPTIONS"}:
        parts = [part for part in path.split("/") if part]
        try:
            if "tasks" in parts:
                index = parts.index("tasks")
                if len(parts) > index + 1 and parts[index + 1] not in {"", "events"}:
                    task = tasks.get(parts[index + 1])
                    if task is not None:
                        persist_task(task, actor_id=str((principal or {}).get("sub") or "system"))
            elif "repositories" in parts:
                index = parts.index("repositories")
                if len(parts) > index + 1:
                    repository = repositories.get(parts[index + 1])
                    if repository is not None:
                        persist_repository(repository)
        except Exception:
            return JSONResponse(
                {"detail": "Persistent state could not be committed; operation was not durably saved"},
                status_code=503,
            )
    return response


@app.get("/api/v1/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "service": "devpilot-api",
        "sandbox_enabled": settings.sandbox_enabled,
        "sandbox_backend": settings.sandbox_backend,
        "persistence_enabled": settings.persistence_enabled,
        "langgraph_checkpointing_enabled": settings.langgraph_checkpointing_enabled,
        "task_queue_enabled": settings.task_queue_enabled,
        "auth_required": settings.auth_required,
    }


@app.get("/api/v1/metrics/agent")
def agent_metrics(request: Request) -> dict:
    if settings.auth_required:
        principal = getattr(request.state, "principal", {})
        allowed_admins = {item.strip() for item in settings.admin_principal_ids.split(",") if item.strip()}
        if str(principal.get("sub")) not in allowed_admins:
            raise HTTPException(status_code=403, detail="Platform administrator permission required")
    metric_tasks = list(restore_tasks().values()) if settings.persistence_enabled else list(tasks.values())
    return aggregate_metrics(metric_tasks)


@app.post("/api/v1/repositories", response_model=Repository, status_code=201)
def create_repository(payload: RepositoryCreate, request: Request) -> Repository:
    repository = Repository(**payload.model_dump())
    repositories[repository.id] = repository
    try:
        persist_repository(repository)
        if settings.auth_required:
            grant_repository(repository.id, str(request.state.principal["sub"]), role="owner")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Repository ownership could not be persisted") from exc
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
    persist_repository(repository)


@app.post("/api/v1/repositories/{repository_id}/index", status_code=202)
def index_repository(repository_id: str, background_tasks: BackgroundTasks) -> dict[str, str]:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    if settings.task_queue_enabled:
        existing_job = get_execution_job_for_repository(repository_id)
        if repository.index_status in {"queued", "indexing"}:
            if existing_job is not None and existing_job["status"] in {"queued", "running"}:
                return {
                    "repository_id": repository_id,
                    "status": existing_job["status"],
                    "job_id": existing_job["job_id"],
                }
            raise HTTPException(status_code=409, detail="Repository indexing is already running")
        if not settings.persistence_enabled:
            raise HTTPException(
                status_code=503,
                detail="Durable repository indexing requires PERSISTENCE_ENABLED=true",
            )
        repository.index_status = "queued"
        repository.index_error = None
        try:
            persist_repository(repository)
            job = enqueue_execution_job(
                job_type="repository_index",
                repository_id=repository.id,
                payload={"branch": repository.default_branch},
                idempotency_key=f"repository-index:{repository.id}:{uuid4().hex}",
            )
        except Exception as exc:
            repository.index_status = "failed"
            repository.index_error = "Unable to create durable repository-index job"
            raise HTTPException(status_code=503, detail=repository.index_error) from exc
        return {
            "repository_id": repository_id,
            "status": job["status"],
            "job_id": job["job_id"],
        }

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


@app.get("/api/v1/repositories/{repository_id}/index/job")
def repository_index_job(repository_id: str) -> dict:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    job = get_execution_job_for_repository(repository_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No durable index job exists for this repository")
    return job


@app.get("/api/v1/repositories/{repository_id}/index")
def repository_index_status(repository_id: str) -> dict:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {
        "repository_id": repository_id,
        "status": repository.index_status,
        "job": get_execution_job_for_repository(repository_id),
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


@app.get("/api/v1/repositories/{repository_id}/graph")
def repository_graph(repository_id: str, limit: int = 200) -> dict:
    if repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        repository_uuid = UUID(repository_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Repository not found") from exc
    if limit < 1 or limit > 1000:
        raise HTTPException(status_code=422, detail="Graph limit must be between 1 and 1000")
    session = get_session()
    try:
        rows = session.execute(
            text("""
                SELECT relationship.id::text AS id,
                       relationship.relation_type,
                       relationship.target_name AS reference_name,
                       relationship.evidence_line,
                       source_symbol.id::text AS source_id,
                       source_symbol.name AS source_name,
                       source_symbol.kind AS source_kind,
                       source_symbol.start_line AS source_start_line,
                       source_file.path AS source_path,
                       target_symbol.id::text AS target_id,
                       target_symbol.name AS resolved_target_name,
                       target_symbol.kind AS target_kind,
                       target_symbol.start_line AS target_start_line,
                       target_file.path AS target_path
                FROM code_relationships relationship
                JOIN code_symbols source_symbol
                  ON source_symbol.id = relationship.source_symbol_id
                JOIN code_files source_file
                  ON source_file.id = source_symbol.file_id
                LEFT JOIN code_symbols target_symbol
                  ON target_symbol.id = relationship.target_symbol_id
                LEFT JOIN code_files target_file
                  ON target_file.id = target_symbol.file_id
                WHERE relationship.repository_id = :repository_id
                ORDER BY source_file.path, relationship.evidence_line
                LIMIT :limit
            """),
            {"repository_id": repository_uuid, "limit": limit},
        ).mappings().all()

        nodes: dict[str, dict] = {}
        edges = []
        for row in rows:
            source_id = row["source_id"]
            nodes[source_id] = {
                "id": source_id,
                "name": row["source_name"],
                "kind": row["source_kind"],
                "path": row["source_path"],
                "line": row["source_start_line"],
            }
            target_id = row["target_id"]
            if target_id:
                nodes[target_id] = {
                    "id": target_id,
                    "name": row["resolved_target_name"],
                    "kind": row["target_kind"],
                    "path": row["target_path"],
                    "line": row["target_start_line"],
                }
            edges.append({
                "id": row["id"],
                "source": source_id,
                "target": target_id,
                "relation": row["relation_type"],
                "target_name": row["reference_name"],
                "resolved_target_name": row["resolved_target_name"],
                "line": row["evidence_line"],
                "resolved": target_id is not None,
            })
        return {
            "repository_id": repository_id,
            "nodes": list(nodes.values()),
            "edges": edges,
            "resolved_edges": sum(1 for edge in edges if edge["resolved"]),
        }
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Repository symbol graph is unavailable") from exc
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
def create_task(payload: TaskCreate, request: Request) -> Task:
    if payload.repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    if settings.auth_required:
        role = repository_role(payload.repository_id, str(request.state.principal["sub"]))
        if role not in {"developer", "maintainer", "owner"}:
            raise HTTPException(status_code=403, detail="Developer repository permission required")
    task = Task(
        repository_id=payload.repository_id,
        description=payload.description,
        base_branch=payload.base_branch or repositories[payload.repository_id].default_branch,
        auto_test=payload.auto_test,
        auto_repair=payload.auto_repair,
    )
    tasks[task.id] = task
    task.events.append({"step": "queued", "status": "completed", "message": "Task accepted"})
    try:
        persist_task(task, actor_id=str(getattr(request.state, "principal", {}).get("sub") or "system"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Task state could not be persisted") from exc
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
        "artifact_ids": task.artifact_ids,
        "pull_request_state": task.pull_request_state,
        "pull_request_review_state": task.pull_request_review_state,
        "pull_request_checks_state": task.pull_request_checks_state,
        "pull_request_branch_protection_state": task.pull_request_branch_protection_state,
    }


@app.get("/api/v1/tasks/{task_id}/events")
async def task_events(task_id: str) -> StreamingResponse:
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    async def stream() -> AsyncIterator[str]:
        last = 0
        while True:
            if settings.persistence_enabled:
                restored = load_task(task_id)
                if restored is not None:
                    tasks[task_id] = restored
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
def run_task(task_id: str, response: Response) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.QUEUED:
        if settings.task_queue_enabled:
            existing_job = get_execution_job_for_task(task_id)
            if existing_job is not None:
                response.status_code = 202
                return {
                    "task_id": task_id,
                    "job_id": existing_job["job_id"],
                    "status": existing_job["status"],
                    "queue": "postgresql-celery",
                }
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

    if settings.task_queue_enabled:
        if not settings.persistence_enabled:
            raise HTTPException(
                status_code=503,
                detail="Durable task execution requires PERSISTENCE_ENABLED=true",
            )
        task.base_commit_sha = repository.indexed_commit_sha
        task.updated_at = utcnow()
        try:
            # Persist the task snapshot before inserting the job row (the job has a task FK).
            persist_task(task, actor_id="system")
            job = enqueue_execution_job(
                task.id,
                job_type="coding_task",
                payload={"indexed_commit_sha": repository.indexed_commit_sha},
                idempotency_key=f"coding-task:{task.id}:generation:v1",
            )
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Coding task could not be durably queued",
            ) from exc

        if not any(event.get("job_id") == job["job_id"] for event in task.events):
            task.events.append({
                "step": "queue",
                "status": "queued",
                "message": "Coding workflow was durably queued for a worker.",
                "job_id": job["job_id"],
            })
            task.updated_at = utcnow()
            try:
                persist_task(task, actor_id="system")
            except Exception as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Queued task event could not be persisted",
                ) from exc

        response.status_code = 202
        return {
            "task_id": task_id,
            "job_id": job["job_id"],
            "status": job["status"],
            "queue": "postgresql-celery",
        }

    task.status = TaskStatus.RUNNING
    task.base_commit_sha = repository.indexed_commit_sha
    task.events.append({
        "step": "workflow",
        "status": "started",
        "message": "Starting repository-grounded coding workflow",
    })
    try:
        persist_task(task, actor_id="system")
    except Exception as exc:
        task.status = TaskStatus.QUEUED
        raise HTTPException(status_code=503, detail="Task could not be durably queued") from exc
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
    task.usage_metrics = result.get("usage_metrics", {})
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


@app.get("/api/v1/tasks/{task_id}/job")
def get_task_job(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    job = get_execution_job_for_task(task_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No durable execution job exists for this task")
    return job


@app.post("/api/v1/tasks/{task_id}/resume")
def resume_task(task_id: str) -> dict:
    if not settings.langgraph_checkpointing_enabled:
        raise HTTPException(status_code=409, detail="Enable durable LangGraph checkpointing before resume")
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.RUNNING:
        raise HTTPException(status_code=409, detail="Only an interrupted running task can be resumed")
    repository = repositories.get(task.repository_id)
    if repository is None or not task.base_commit_sha:
        raise HTTPException(status_code=409, detail="Task repository or pinned base commit is unavailable")
    result = resume_task_graph(task.id)
    task.plan = result.get("plan", {})
    task.diff = result.get("diff", "")
    task.patch_files = result.get("changes", [])
    task.review = result.get("review", {})
    task.review_approved = bool(result.get("review_approved"))
    task.revision_count = int(result.get("revision_count", 0))
    task.retrieved_paths = result.get("retrieved_paths", [])
    task.usage_metrics = result.get("usage_metrics", {})
    task.errors = result.get("errors", [])
    if task.errors or not task.diff.strip() or not task.review_approved:
        task.status = TaskStatus.FAILED
    else:
        task.status = TaskStatus.WAITING_APPROVAL
        task.events.append({
            "step": "resume",
            "status": "approval_required",
            "message": "The interrupted workflow resumed. Human approval is required for its proposed patch.",
        })
    task.updated_at = utcnow()
    return {"task_id": task_id, "status": task.status, "errors": task.errors}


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


def _merge_usage_metrics(previous: dict, current: dict) -> dict:
    if not current:
        return previous
    merged = dict(previous)
    for key in ("input_tokens", "output_tokens", "total_tokens", "estimated_cost_usd"):
        merged[key] = (float(previous.get(key, 0)) + float(current.get(key, 0)))
        if key != "estimated_cost_usd":
            merged[key] = int(merged[key])
    merged["model"] = current.get("model", previous.get("model", settings.openai_model))
    return merged


def _attempt_autonomous_repair(task: Task, repository: Repository) -> None:
    if (
        not settings.auto_repair_enabled
        or not task.auto_repair
        or task.repair_attempts >= settings.max_repair_attempts
        or not task.test_result
    ):
        return
    task.repair_attempts += 1
    task.events.append({
        "step": "autonomous_repair",
        "status": "started",
        "message": f"Analyzing test failure and generating repair attempt {task.repair_attempts}",
    })
    instruction = build_repair_instruction(
        task.description,
        task.test_result,
        task.repair_attempts,
        settings.max_repair_attempts,
    )
    result = run_task_graph(
        task=task.description,
        repository_id=repository.id,
        clone_url=repository.clone_url,
        branch=task.base_branch,
        indexed_commit_sha=task.base_commit_sha or "",
        task_id=task.id,
        repair_feedback=instruction,
    )
    task.usage_metrics = _merge_usage_metrics(task.usage_metrics, result.get("usage_metrics", {}))
    task.plan = result.get("plan", {})
    task.diff = result.get("diff", "")
    task.patch_files = result.get("changes", [])
    task.review = result.get("review", {})
    task.review_approved = bool(result.get("review_approved"))
    task.revision_count = int(result.get("revision_count", 0))
    task.retrieved_paths = result.get("retrieved_paths", [])
    task.errors = result.get("errors", [])
    task.approved_at = None
    task.approval_comment = None
    task.publish_error = None
    task.pull_request_url = None
    task.pull_request_number = None
    task.pull_request_branch = None
    task.pull_request_commit_sha = None
    task.updated_at = utcnow()
    if not task.errors and task.diff.strip() and task.review_approved and task.patch_files:
        task.status = TaskStatus.WAITING_APPROVAL
        task.events.append({
            "step": "autonomous_repair",
            "status": "approval_required",
            "message": "A revised patch passed validation and AI review. Fresh human approval is required before re-running tests.",
        })
    else:
        task.status = TaskStatus.FAILED
        task.events.append({
            "step": "autonomous_repair",
            "status": "failed",
            "message": "Repair did not produce a valid AI-reviewed patch; no execution or GitHub write was attempted.",
            "errors": task.errors,
        })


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
        "message": "Rebuilding the approved commit snapshot and running allowlisted language-specific tests in an isolated container",
    })
    try:
        source = GitHubRepositorySource(token=get_github_token(parse_github_url(repository.clone_url), access="read"))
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
        runner = RemoteSandboxRunner() if settings.sandbox_backend == "remote" else SandboxRunner()
        test_result = runner.run_tests(workspace)
        result_data = test_result.as_dict()
        artifact_payloads = result_data.pop("artifacts", [])
        task.artifact_ids = persist_artifacts(task.id, artifact_payloads)
        result_data["artifact_count"] = len(task.artifact_ids)
        task.test_result = result_data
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
            _attempt_autonomous_repair(task, repository)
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



@app.get("/api/v1/tasks/{task_id}/artifacts")
def get_task_artifacts(task_id: str) -> dict:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task_id,
        "artifacts": list_task_artifacts(task_id),
    }


@app.get("/api/v1/tasks/{task_id}/artifacts/{artifact_id}")
def download_task_artifact(task_id: str, artifact_id: str):
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    artifact = load_task_artifact(task_id, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    try:
        content = base64.b64decode(artifact["content_base64"], validate=True)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=500, detail="Stored artifact is corrupt") from exc
    filename = str(artifact.get("filename", "artifact.bin")).replace('"', "").replace("\\", "_")
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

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
            "- Approved repository test profiles passed in a disposable sandbox with network disabled\n\n"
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
        writer = GitHubService(token=get_github_token(repository_name, access="write"))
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
        task.pull_request_branch_protection_state = result.branch_protection_state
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
            "branch_protection_state": result.branch_protection_state,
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
