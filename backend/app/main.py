import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.agents.graph import run_task_graph
from app.core.config import settings
from app.models import ApprovalRequest, Repository, RepositoryCreate, Task, TaskCreate, TaskStatus
from app.store import repositories, tasks

app = FastAPI(title=settings.app_name, version="0.1.0", description="Human-supervised AI coding agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "devpilot-api"}


@app.post("/api/v1/repositories", response_model=Repository, status_code=201)
def create_repository(payload: RepositoryCreate) -> Repository:
    repository = Repository(**payload.model_dump())
    repositories[repository.id] = repository
    return repository


@app.post("/api/v1/repositories/{repository_id}/index")
def index_repository(repository_id: str) -> dict[str, str]:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    # This only records the request. Remote clone/indexing is not enabled in this scaffold.
    return {"repository_id": repository_id, "status": "indexing_not_configured"}


@app.get("/api/v1/repositories/{repository_id}/structure")
def repository_structure(repository_id: str) -> dict:
    if repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {
        "repository_id": repository_id,
        "files": [],
        "message": "Connect a secure indexing workspace to populate files.",
    }


@app.post("/api/v1/tasks", response_model=Task, status_code=202)
def create_task(payload: TaskCreate) -> Task:
    if payload.repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    task = Task(
        repository_id=payload.repository_id,
        description=payload.description,
        base_branch=payload.base_branch,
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
def get_diff(task_id: str) -> dict[str, str | list[str]]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task_id, "diff": task.diff, "review": task.review, "errors": task.errors}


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
                yield f"event: agent_status\ndata: {json.dumps(event)}\n\n"
                last += 1
            if current.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.REJECTED}:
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
    task.status = TaskStatus.RUNNING
    result = run_task_graph(task.description)
    task.plan = result.get("plan", [])
    task.diff = result.get("diff", "")
    task.review = result.get("review", "")
    task.errors = result.get("errors", [])

    # Never request approval for an empty or invalid patch.
    if not task.diff.strip() or task.errors:
        task.status = TaskStatus.FAILED
        task.events.append({
            "step": "plan_and_patch",
            "status": "failed",
            "message": "No valid patch was generated. Repository retrieval and model-backed patch generation are not configured yet.",
            "errors": task.errors,
        })
        return {"task_id": task_id, "status": task.status, "plan": task.plan, "errors": task.errors}

    task.status = TaskStatus.WAITING_APPROVAL
    task.events.append({
        "step": "plan_and_patch",
        "status": "completed",
        "message": "Patch draft prepared; human approval required.",
    })
    return {"task_id": task_id, "status": task.status, "plan": task.plan}


@app.post("/api/v1/tasks/{task_id}/approve")
def approve_task(task_id: str, payload: ApprovalRequest) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.WAITING_APPROVAL or not task.diff.strip():
        raise HTTPException(status_code=409, detail="Task has no valid patch awaiting approval")
    task.events.append({
        "step": "human_approval",
        "status": "completed",
        "message": payload.comment or "Approved by user",
    })
    task.status = TaskStatus.TESTING
    return {
        "task_id": task_id,
        "status": "approved_for_testing",
        "note": "Wire a hardened isolated runner before enabling execution.",
    }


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
    return {"task_id": task_id, "status": "rejected"}
