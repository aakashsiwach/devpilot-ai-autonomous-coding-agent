"""Celery entry points for durable, human-supervised coding tasks."""
from __future__ import annotations

import logging
import os
import socket
from uuid import uuid4

from app.agents.graph import run_task_graph
from app.core.config import settings
from app.models import TaskStatus, utcnow
from app.persistence import load_repository, load_task, persist_repository, persist_task
from app.rag.index_tasks import run_repository_index
from app.worker.celery_app import celery_app
from app.worker.jobs import (
    claim_execution_job,
    complete_execution_job,
    finalize_exhausted_execution_jobs,
    reserve_execution_jobs_for_dispatch,
    retry_or_fail_execution_job,
)

logger = logging.getLogger(__name__)


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"


def _record_worker_event(task, step: str, status: str, message: str) -> None:
    task.events.append({
        "step": step,
        "status": status,
        "message": message[:1000],
        "timestamp": utcnow().isoformat(),
    })
    task.updated_at = utcnow()


@celery_app.task(name="devpilot.execute_coding_job", acks_late=True, reject_on_worker_lost=True)
def execute_coding_job(job_id: str) -> dict:
    """Run one durable job after acquiring its PostgreSQL lease."""
    if not settings.persistence_enabled:
        raise RuntimeError("Coding workers require PERSISTENCE_ENABLED=true")

    worker_id = _worker_id()
    job = claim_execution_job(job_id, worker_id)
    if job is None:
        return {"job_id": job_id, "status": "not_claimed"}

    task = None
    repository = None
    try:
        if job["job_type"] == "repository_index":
            repository_id = str(job.get("repository_id") or "")
            repository = load_repository(repository_id) if repository_id else None
            if repository is None:
                raise RuntimeError("Queued repository-index job has no repository snapshot")
            if repository.index_status == "indexed" and repository.indexed_commit_sha:
                complete_execution_job(job_id, worker_id)
                return {
                    "job_id": job_id,
                    "repository_id": repository.id,
                    "status": "already_indexed",
                    "commit_sha": repository.indexed_commit_sha,
                }
            repository.index_status = "indexing"
            repository.index_error = None
            persist_repository(repository)
            payload = job.get("payload", {})
            result = run_repository_index(
                repository.id,
                repository.clone_url,
                str(payload.get("branch") or repository.default_branch),
            )
            repository = load_repository(repository.id) or repository
            repository.indexed = True
            repository.index_status = "indexed"
            repository.index_error = None
            repository.indexed_commit_sha = result["commit_sha"]
            repository.indexed_file_count = int(result["files_seen"])
            repository.indexed_chunk_count = int(result["indexed_chunks_total"])
            persist_repository(repository)
            if not complete_execution_job(job_id, worker_id):
                logger.warning("Worker lost the lease before completing index job %s", job_id)
                return {"job_id": job_id, "repository_id": repository.id, "status": "lease_lost"}
            return {
                "job_id": job_id,
                "repository_id": repository.id,
                "status": "indexed",
                "commit_sha": repository.indexed_commit_sha,
                "files": repository.indexed_file_count,
                "chunks": repository.indexed_chunk_count,
            }

        if job["job_type"] != "coding_task":
            raise ValueError(f"Unsupported execution job type: {job['job_type']}")

        task = load_task(job["task_id"])
        if task is None:
            raise RuntimeError("Queued task snapshot no longer exists")
        repository = load_repository(task.repository_id)
        if repository is None:
            raise RuntimeError("Task repository snapshot no longer exists")

        terminal_states = {
            TaskStatus.WAITING_APPROVAL,
            TaskStatus.APPROVED,
            TaskStatus.TESTING,
            TaskStatus.PUBLISHING,
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.REJECTED,
        }
        if task.status in terminal_states:
            complete_execution_job(job_id, worker_id)
            return {"job_id": job_id, "task_id": task.id, "status": "already_processed"}

        pinned_sha = str(job.get("payload", {}).get("indexed_commit_sha") or "")
        if not pinned_sha:
            raise RuntimeError("Durable coding job is missing its indexed commit SHA")

        task.status = TaskStatus.RUNNING
        task.base_commit_sha = pinned_sha
        _record_worker_event(
            task,
            "worker",
            "started",
            f"Worker {worker_id} claimed the durable coding job (attempt {job['attempts']}).",
        )
        persist_task(task, actor_id="worker")

        result = run_task_graph(
            task=task.description,
            repository_id=repository.id,
            clone_url=repository.clone_url,
            branch=task.base_branch,
            indexed_commit_sha=pinned_sha,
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
            _record_worker_event(
                task,
                "workflow",
                "failed",
                "No patch passed validation and AI review; no approval or write action is available.",
            )
        else:
            task.status = TaskStatus.WAITING_APPROVAL
            _record_worker_event(
                task,
                "human_approval",
                "required",
                "Patch passed validation and AI review. Human approval is required.",
            )

        persist_task(task, actor_id="worker")
        if not complete_execution_job(job_id, worker_id):
            logger.warning("Worker lost the lease before completing job %s", job_id)
            return {"job_id": job_id, "task_id": task.id, "status": "lease_lost"}
        return {"job_id": job_id, "task_id": task.id, "status": str(task.status)}
    except Exception as exc:
        error = f"Worker execution failed: {str(exc)[:1500]}"
        retry_scheduled = retry_or_fail_execution_job(job_id, worker_id, error)
        if job.get("task_id") and task is None:
            task = load_task(job["task_id"])
        if task is not None:
            already_finalized = task.status in {
                TaskStatus.WAITING_APPROVAL,
                TaskStatus.APPROVED,
                TaskStatus.TESTING,
                TaskStatus.PUBLISHING,
                TaskStatus.COMPLETED,
                TaskStatus.FAILED,
                TaskStatus.REJECTED,
            }
            if already_finalized:
                # A database acknowledgement may fail after the final task snapshot was
                # committed. Do not overwrite a good patch with a false failure; the
                # dispatcher will redeliver the job and complete it without regenerating.
                logger.warning(
                    "Task %s already has a final generation state; leaving its snapshot intact",
                    task.id,
                )
            elif retry_scheduled:
                _record_worker_event(task, "worker", "retry_scheduled", error)
                persist_task(task, actor_id="worker")
            else:
                task.status = TaskStatus.FAILED
                task.errors = (task.errors + [error])[-20:]
                _record_worker_event(task, "worker", "failed", error)
                persist_task(task, actor_id="worker")
        if job.get("repository_id"):
            repository = load_repository(job["repository_id"])
            if repository is not None:
                if retry_scheduled:
                    repository.index_status = "queued"
                    repository.index_error = error[:2000]
                else:
                    repository.index_status = "failed"
                    repository.index_error = error[:2000]
                persist_repository(repository)
        logger.exception("Durable execution job %s failed", job_id)
        return {
            "job_id": job_id,
            "task_id": job.get("task_id"),
            "repository_id": job.get("repository_id"),
            "status": "retry_scheduled" if retry_scheduled else "failed",
            "error": error,
        }


@celery_app.task(name="devpilot.dispatch_pending_execution_jobs")
def dispatch_pending_execution_jobs(limit: int = 100) -> dict:
    """Periodic outbox-style dispatcher; DB rows survive Redis outages and API restarts."""
    failed = finalize_exhausted_execution_jobs()
    job_ids = reserve_execution_jobs_for_dispatch(limit)
    dispatched = 0
    for job_id in job_ids:
        try:
            celery_app.send_task("devpilot.execute_coding_job", args=[job_id])
            dispatched += 1
        except Exception:
            # Keep the dispatch reservation. The next beat cycle retries after the
            # configured dispatch retry interval, without losing the durable job.
            logger.exception("Could not publish Celery wake-up for durable job %s", job_id)
    return {"reconciled_failed": failed, "reserved": len(job_ids), "dispatched": dispatched}
