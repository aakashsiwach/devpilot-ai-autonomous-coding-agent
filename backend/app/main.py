from collections.abc import AsyncIterator
import asyncio
import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.core.config import settings
from app.models import ApprovalRequest, Repository, RepositoryCreate, Task, TaskCreate, TaskStatus
from app.store import repositories, tasks
from app.agents.graph import run_task_graph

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
    # Indexing is intentionally an adapter boundary; clone credentials and workspace policy
    # must be implemented before enabling remote repository ingestion.
    repository.indexed = True
    repositories[repository_id] = repository
    return {"repository_id": repository_id, "status": "index_requested"}


@app.get("/api/v1/repositories/{repository_id}/structure")
def repository_structure(repository_id: str) -> dict:
    repository = repositories.get(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    return {"repository_id": repository_id, "files": [], "message": "Connect an indexing workspace to populate files."}


@app.post("/api/v1/tasks", response_model=Task, status_code=202)
def create_task(payload: TaskCreate) -> Task:
    if payload.repository_id not in repositories:
        raise HTTPException(status_code=404, detail="Repository not found")
    task = Task(repository_id=payload.repository_id, description=payload.description)
    tasks[task.id] = task
    # In production enqueue a Celery job; this endpoint only records a task.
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
def get_diff(task_id: str) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task_id, "diff": task.diff, "review": task.review}


@app.get("/api/v1/tasks/{task_id}/events")
async def task_events(task_id: str) -> StreamingResponse:
    task = tasks.get(task_id)
    if not task:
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
    result = run_task_graph(task.description)
    task.plan = result.get("plan", [])
    task.diff = result.get("diff", "")
    task.review = result.get("review", "")
    task.status = TaskStatus.WAITING_APPROVAL
    task.events.append({"step": "plan_and_patch", "status": "completed", "message": "Draft prepared; approval required"})
    return {"task_id": task_id, "status": task.status, "plan": task.plan}


@app.post("/api/v1/tasks/{task_id}/approve")
def approve_task(task_id: str, payload: ApprovalRequest) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.WAITING_APPROVAL:
        raise HTTPException(status_code=409, detail="Task is not waiting for approval")
    task.events.append({"step": "human_approval", "status": "completed", "message": payload.comment or "Approved by user"})
    task.status = TaskStatus.TESTING
    return {"task_id": task_id, "status": "approved_for_testing", "note": "Wire an isolated runner before enabling execution."}


@app.post("/api/v1/tasks/{task_id}/reject")
def reject_task(task_id: str, payload: ApprovalRequest) -> dict[str, str]:
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.WAITING_APPROVAL:
        raise HTTPException(status_code=409, detail="Task is not waiting for approval")
    task.status = TaskStatus.REJECTED
    task.events.append({"step": "human_approval", "status": "rejected", "message": payload.comment or "Rejected by user"})
    return {"task_id": task_id, "status": "rejected"}
