"""Durable PostgreSQL job ledger and idempotent worker-claim operations."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db import get_session
from app.db_models import ExecutionJobRecord, RepositoryRecord, TaskStateRecord


def _as_uuid(value: str) -> UUID:
    return UUID(str(value))


def _public_job(row: ExecutionJobRecord, *, created: bool = False) -> dict:
    return {
        "job_id": str(row.id),
        "task_id": str(row.task_id) if row.task_id else None,
        "repository_id": str(row.repository_id) if row.repository_id else None,
        "job_type": row.job_type,
        "status": row.status,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "available_at": row.available_at.isoformat() if row.available_at else None,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        "created": created,
    }


def enqueue_execution_job(
    task_id: str | None = None,
    *,
    job_type: str,
    payload: dict,
    idempotency_key: str,
    repository_id: str | None = None,
) -> dict:
    """Insert once per idempotency key; safe to call after an API timeout/retry."""
    if not settings.persistence_enabled:
        raise RuntimeError("Durable execution jobs require PERSISTENCE_ENABLED=true")
    if job_type == "coding_task":
        if not task_id or repository_id:
            raise ValueError("Coding jobs require task_id and must not set repository_id")
    elif job_type == "repository_index":
        if not repository_id or task_id:
            raise ValueError("Index jobs require repository_id and must not set task_id")
    else:
        raise ValueError("Unsupported execution job type")
    if not idempotency_key or len(idempotency_key) > 160:
        raise ValueError("A bounded idempotency key is required")

    session = get_session()
    try:
        existing = session.scalar(select(ExecutionJobRecord).where(
            ExecutionJobRecord.job_type == job_type,
            ExecutionJobRecord.idempotency_key == idempotency_key,
        ))
        if existing is not None:
            return _public_job(existing)
        row = ExecutionJobRecord(
            task_id=_as_uuid(task_id) if task_id else None,
            repository_id=_as_uuid(repository_id) if repository_id else None,
            job_type=job_type,
            idempotency_key=idempotency_key,
            payload=payload,
            max_attempts=settings.worker_job_max_attempts,
            status="queued",
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _public_job(row, created=True)
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(ExecutionJobRecord).where(
            ExecutionJobRecord.job_type == job_type,
            ExecutionJobRecord.idempotency_key == idempotency_key,
        ))
        if existing is None:
            raise
        return _public_job(existing)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_execution_job_for_task(task_id: str) -> dict | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        row = session.scalar(
            select(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.task_id == _as_uuid(task_id),
                ExecutionJobRecord.job_type == "coding_task",
            )
            .order_by(ExecutionJobRecord.created_at.desc())
            .limit(1)
        )
        return _public_job(row) if row else None
    finally:
        session.close()


def get_execution_job_for_repository(repository_id: str) -> dict | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        row = session.scalar(
            select(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.repository_id == _as_uuid(repository_id),
                ExecutionJobRecord.job_type == "repository_index",
            )
            .order_by(ExecutionJobRecord.created_at.desc())
            .limit(1)
        )
        return _public_job(row) if row else None
    finally:
        session.close()


def claim_execution_job(job_id: str, worker_id: str) -> dict | None:
    """Atomically claim a queued job or reclaim a worker lease that has expired."""
    now = datetime.now(UTC)
    lease_cutoff = now - timedelta(seconds=settings.worker_job_lease_seconds)
    session = get_session()
    try:
        statement = (
            update(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.id == _as_uuid(job_id),
                ExecutionJobRecord.attempts < ExecutionJobRecord.max_attempts,
                or_(
                    and_(
                        ExecutionJobRecord.status == "queued",
                        ExecutionJobRecord.available_at <= now,
                    ),
                    and_(
                        ExecutionJobRecord.status == "running",
                        ExecutionJobRecord.locked_at.is_not(None),
                        ExecutionJobRecord.locked_at <= lease_cutoff,
                    ),
                ),
            )
            .values(
                status="running",
                attempts=ExecutionJobRecord.attempts + 1,
                locked_at=now,
                locked_by=worker_id[:160],
                dispatched_at=None,
                updated_at=now,
            )
            .returning(ExecutionJobRecord)
        )
        row = session.execute(statement).scalar_one_or_none()
        session.commit()
        if row is None:
            return None
        return {
            "job_id": str(row.id),
            "task_id": str(row.task_id) if row.task_id else None,
            "repository_id": str(row.repository_id) if row.repository_id else None,
            "job_type": row.job_type,
            "payload": row.payload or {},
            "attempts": row.attempts,
            "max_attempts": row.max_attempts,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def complete_execution_job(job_id: str, worker_id: str) -> bool:
    now = datetime.now(UTC)
    session = get_session()
    try:
        result = session.execute(
            update(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.id == _as_uuid(job_id),
                ExecutionJobRecord.status == "running",
                ExecutionJobRecord.locked_by == worker_id[:160],
            )
            .values(
                status="completed",
                locked_at=None,
                locked_by=None,
                last_error=None,
                finished_at=now,
                updated_at=now,
            )
        )
        session.commit()
        return bool(result.rowcount)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def retry_or_fail_execution_job(job_id: str, worker_id: str, error: str) -> bool:
    """Release a failed lease; return True when the durable ledger scheduled a retry."""
    now = datetime.now(UTC)
    session = get_session()
    try:
        row = session.get(ExecutionJobRecord, _as_uuid(job_id))
        if row is None or row.status != "running" or row.locked_by != worker_id[:160]:
            return False
        row.last_error = error[:2000]
        row.locked_at = None
        row.locked_by = None
        row.updated_at = now
        if row.attempts < row.max_attempts:
            row.status = "queued"
            delay = min(60, 5 * (2 ** max(row.attempts - 1, 0)))
            row.available_at = now + timedelta(seconds=delay)
            row.dispatched_at = None
            session.commit()
            return True
        row.status = "failed"
        row.finished_at = now
        session.commit()
        return False
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reserve_execution_jobs_for_dispatch(limit: int = 100) -> list[str]:
    """Reserve due jobs for dispatch; stale running jobs are redelivered after lease expiry."""
    now = datetime.now(UTC)
    lease_cutoff = now - timedelta(seconds=settings.worker_job_lease_seconds)
    dispatch_cutoff = now - timedelta(seconds=settings.worker_dispatch_retry_seconds)
    session = get_session()
    try:
        rows = session.scalars(
            select(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.attempts < ExecutionJobRecord.max_attempts,
                or_(
                    and_(
                        ExecutionJobRecord.status == "queued",
                        ExecutionJobRecord.available_at <= now,
                    ),
                    and_(
                        ExecutionJobRecord.status == "running",
                        ExecutionJobRecord.locked_at.is_not(None),
                        ExecutionJobRecord.locked_at <= lease_cutoff,
                    ),
                ),
                or_(
                    ExecutionJobRecord.dispatched_at.is_(None),
                    ExecutionJobRecord.dispatched_at <= dispatch_cutoff,
                ),
            )
            .order_by(ExecutionJobRecord.created_at)
            .limit(max(1, min(limit, 500)))
            .with_for_update(skip_locked=True)
        ).all()
        job_ids = []
        for row in rows:
            row.dispatched_at = now
            row.updated_at = now
            job_ids.append(str(row.id))
        session.commit()
        return job_ids
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def finalize_exhausted_execution_jobs() -> int:
    """Fail abandoned jobs after their final lease expires and reconcile entity state."""
    now = datetime.now(UTC)
    lease_cutoff = now - timedelta(seconds=settings.worker_job_lease_seconds)
    session = get_session()
    try:
        rows = session.scalars(
            select(ExecutionJobRecord)
            .where(
                ExecutionJobRecord.status == "running",
                ExecutionJobRecord.locked_at.is_not(None),
                ExecutionJobRecord.locked_at <= lease_cutoff,
                ExecutionJobRecord.attempts >= ExecutionJobRecord.max_attempts,
            )
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            error = row.last_error or f"Worker lease expired after {row.attempts} execution attempts."
            row.status = "failed"
            row.last_error = error[:2000]
            row.locked_at = None
            row.locked_by = None
            row.finished_at = now
            row.updated_at = now

            if row.task_id is not None:
                task_record = session.get(TaskStateRecord, row.task_id)
                if task_record is not None and task_record.state.get("status") == "running":
                    state = dict(task_record.state)
                    errors = list(state.get("errors", []))
                    errors.append(error[:1500])
                    state["errors"] = errors[-20:]
                    state["status"] = "failed"
                    state["updated_at"] = now.isoformat()
                    events = list(state.get("events", []))
                    events.append({
                        "step": "worker",
                        "status": "failed",
                        "message": "Worker lease expired after the retry limit was exhausted.",
                        "timestamp": now.isoformat(),
                    })
                    state["events"] = events
                    task_record.state = state
                    task_record.status = "failed"
                    task_record.updated_at = now
            elif row.repository_id is not None:
                repository = session.get(RepositoryRecord, row.repository_id)
                if repository is not None and repository.index_status in {"queued", "indexing"}:
                    repository.index_status = "failed"
                    repository.index_error = error[:2000]
        session.commit()
        return len(rows)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
