"""Durable task, approval, audit, repository and usage persistence."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db import get_session
from app.db_models import (
    AgentUsageRecord,
    GitHubWebhookDelivery,
    RepositoryGrant,
    RepositoryRecord,
    TaskApprovalRecord,
    TaskAuditRecord,
    TaskStateRecord,
    TaskTestRunRecord,
    TaskArtifactRecord,
)
from app.models import Repository, Task


def _uuid(value: str) -> UUID:
    return UUID(str(value))


def persist_repository(repository: Repository) -> None:
    if not settings.persistence_enabled:
        return
    session = get_session()
    try:
        record = session.get(RepositoryRecord, _uuid(repository.id))
        if record is None:
            record = RepositoryRecord(
                id=_uuid(repository.id),
                name=repository.name,
                clone_url=repository.clone_url,
                default_branch=repository.default_branch,
            )
            session.add(record)
        record.index_status = repository.index_status
        record.indexed_commit_sha = repository.indexed_commit_sha
        record.indexed_file_count = repository.indexed_file_count
        record.indexed_chunk_count = repository.indexed_chunk_count
        record.index_error = repository.index_error
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def restore_repositories() -> dict[str, Repository]:
    if not settings.persistence_enabled:
        return {}
    session = get_session()
    try:
        rows = session.scalars(select(RepositoryRecord)).all()
        return {
            str(row.id): Repository(
                id=str(row.id),
                name=row.name,
                clone_url=row.clone_url,
                default_branch=row.default_branch,
                indexed=row.index_status == "indexed",
                index_status=row.index_status,
                index_error=row.index_error,
                indexed_commit_sha=row.indexed_commit_sha,
                indexed_file_count=row.indexed_file_count,
                indexed_chunk_count=row.indexed_chunk_count,
                created_at=row.created_at or datetime.now(UTC),
            )
            for row in rows
        }
    finally:
        session.close()


def persist_task(task: Task, actor_id: str | None = None) -> None:
    if not settings.persistence_enabled:
        return
    task_id = _uuid(task.id)
    session = get_session()
    try:
        record = session.get(TaskStateRecord, task_id)
        state = task.model_dump(mode="json")
        if record is None:
            record = TaskStateRecord(
                id=task_id,
                repository_id=task.repository_id,
                status=str(task.status),
                state=state,
                created_at=task.created_at,
                updated_at=task.updated_at,
            )
            session.add(record)
        else:
            record.repository_id = task.repository_id
            record.status = str(task.status)
            record.state = state
            record.updated_at = task.updated_at

        event_count = int(session.scalar(
            select(func.count(TaskAuditRecord.id)).where(TaskAuditRecord.task_id == task_id)
        ) or 0)
        for sequence, event in enumerate(task.events[event_count:], start=event_count):
            session.add(TaskAuditRecord(
                task_id=task_id,
                sequence=sequence,
                actor_id=actor_id,
                event=event,
            ))

        if task.approved_at is not None and task.diff:
            patch_hash = hashlib.sha256(task.diff.encode("utf-8")).hexdigest()
            existing_approval = session.scalar(select(TaskApprovalRecord.id).where(
                TaskApprovalRecord.task_id == task_id,
                TaskApprovalRecord.patch_sha256 == patch_hash,
                TaskApprovalRecord.approved_at == task.approved_at,
            ))
            if existing_approval is None:
                session.add(TaskApprovalRecord(
                    task_id=task_id,
                    patch_sha256=patch_hash,
                    approved_by=actor_id,
                    comment=task.approval_comment,
                    approved_at=task.approved_at,
                ))

        if task.test_result:
            encoded = json.dumps(task.test_result, sort_keys=True, default=str)
            result_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            existing_run = session.scalar(select(TaskTestRunRecord.id).where(
                TaskTestRunRecord.task_id == task_id,
                TaskTestRunRecord.result_sha256 == result_hash,
            ))
            if existing_run is None:
                session.add(TaskTestRunRecord(
                    task_id=task_id,
                    result_sha256=result_hash,
                    result=task.test_result,
                    artifact_uri=task.test_result.get("artifact_uri"),
                ))

        if task.usage_metrics:
            usage_record = session.scalar(
                select(AgentUsageRecord).where(AgentUsageRecord.task_id == task_id).limit(1)
            )
            if usage_record is None:
                usage_record = AgentUsageRecord(task_id=task_id, model=settings.openai_model)
                session.add(usage_record)
            usage_record.model = str(task.usage_metrics.get("model", settings.openai_model))
            usage_record.input_tokens = int(task.usage_metrics.get("input_tokens", 0))
            usage_record.output_tokens = int(task.usage_metrics.get("output_tokens", 0))
            usage_record.total_tokens = int(task.usage_metrics.get("total_tokens", 0))
            usage_record.estimated_cost_usd = float(task.usage_metrics.get("estimated_cost_usd", 0))
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def load_task(task_id: str) -> Task | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        row = session.get(TaskStateRecord, _uuid(task_id))
        return Task.model_validate(row.state) if row else None
    finally:
        session.close()


def load_repository(repository_id: str) -> Repository | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        row = session.get(RepositoryRecord, _uuid(repository_id))
        if row is None:
            return None
        return Repository(
            id=str(row.id), name=row.name, clone_url=row.clone_url,
            default_branch=row.default_branch, indexed=row.index_status == "indexed",
            index_status=row.index_status, index_error=row.index_error,
            indexed_commit_sha=row.indexed_commit_sha,
            indexed_file_count=row.indexed_file_count,
            indexed_chunk_count=row.indexed_chunk_count,
            created_at=row.created_at or datetime.now(UTC),
        )
    finally:
        session.close()


def restore_tasks() -> dict[str, Task]:
    if not settings.persistence_enabled:
        return {}
    session = get_session()
    try:
        rows = session.scalars(select(TaskStateRecord)).all()
        restored: dict[str, Task] = {}
        for row in rows:
            task = Task.model_validate(row.state)
            restored[task.id] = task
        return restored
    finally:
        session.close()


def grant_repository(repository_id: str, principal_id: str, role: str = "viewer") -> None:
    if not settings.persistence_enabled:
        raise RuntimeError("Repository grants require durable persistence")
    if role not in {"viewer", "developer", "maintainer", "owner"}:
        raise ValueError("Invalid repository role")
    session = get_session()
    try:
        grant = session.get(RepositoryGrant, (repository_id, principal_id))
        if grant is None:
            session.add(RepositoryGrant(
                repository_id=repository_id,
                principal_id=principal_id,
                role=role,
            ))
        else:
            grant.role = role
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def repository_role(repository_id: str, principal_id: str) -> str | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        grant = session.get(RepositoryGrant, (repository_id, principal_id))
        return grant.role if grant else None
    finally:
        session.close()


def task_repository_id(task_id: str) -> str | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        record = session.get(TaskStateRecord, _uuid(task_id))
        return record.repository_id if record else None
    finally:
        session.close()


def record_webhook_delivery(delivery_id: str, event_name: str, payload: dict, payload_hash: str) -> bool:
    if not settings.persistence_enabled:
        raise RuntimeError("GitHub webhook deduplication requires durable persistence")
    session = get_session()
    try:
        session.add(GitHubWebhookDelivery(
            delivery_id=delivery_id,
            event_name=event_name,
            payload_sha256=payload_hash,
            payload=payload,
        ))
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        return False
    finally:
        session.close()


def record_usage(task_id: str, usage: dict) -> None:
    if not settings.persistence_enabled or not usage:
        return
    session = get_session()
    try:
        session.add(AgentUsageRecord(
            task_id=_uuid(task_id),
            model=str(usage.get("model", settings.openai_model)),
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
            total_tokens=int(usage.get("total_tokens", 0)),
            estimated_cost_usd=float(usage.get("estimated_cost_usd", 0)),
        ))
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def aggregate_metrics(tasks: list[Task]) -> dict:
    testable = [task for task in tasks if task.test_result]
    passed = sum(bool(task.test_result.get("passed")) for task in testable)
    token_input = sum(int(task.usage_metrics.get("input_tokens", 0)) for task in tasks)
    token_output = sum(int(task.usage_metrics.get("output_tokens", 0)) for task in tasks)
    cost = sum(float(task.usage_metrics.get("estimated_cost_usd", 0)) for task in tasks)
    return {
        "tasks_total": len(tasks),
        "patches_review_approved": sum(bool(task.review_approved and task.diff) for task in tasks),
        "test_runs": len(testable),
        "test_pass_rate": round(passed / len(testable), 4) if testable else 0.0,
        "patch_success_rate": round(passed / len(tasks), 4) if tasks else 0.0,
        "repair_attempts": sum(task.repair_attempts for task in tasks),
        "input_tokens": token_input,
        "output_tokens": token_output,
        "total_tokens": token_input + token_output,
        "estimated_cost_usd": round(cost, 8),
    }


def persist_artifacts(task_id: str, artifacts: list[dict]) -> list[str]:
    if not settings.persistence_enabled or not artifacts:
        return []
    session = get_session()
    try:
        ids = []
        for artifact in artifacts:
            digest = str(artifact["sha256"])
            existing = session.scalar(select(TaskArtifactRecord).where(
                TaskArtifactRecord.task_id == _uuid(task_id),
                TaskArtifactRecord.sha256 == digest,
            ))
            if existing:
                ids.append(str(existing.id))
                continue
            row = TaskArtifactRecord(
                task_id=_uuid(task_id),
                filename=str(artifact["filename"])[:255],
                media_type=str(artifact["media_type"])[:128],
                sha256=digest,
                content_base64=str(artifact["content_base64"]),
            )
            session.add(row)
            session.flush()
            ids.append(str(row.id))
        session.commit()
        return ids
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def list_task_artifacts(task_id: str) -> list[dict]:
    if not settings.persistence_enabled:
        return []
    session = get_session()
    try:
        rows = session.scalars(select(TaskArtifactRecord).where(
            TaskArtifactRecord.task_id == _uuid(task_id)
        ).order_by(TaskArtifactRecord.created_at)).all()
        return [{
            "id": str(row.id),
            "filename": row.filename,
            "media_type": row.media_type,
            "sha256": row.sha256,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        } for row in rows]
    finally:
        session.close()


def load_task_artifact(task_id: str, artifact_id: str) -> dict | None:
    if not settings.persistence_enabled:
        return None
    session = get_session()
    try:
        row = session.get(TaskArtifactRecord, _uuid(artifact_id))
        if row is None or row.task_id != _uuid(task_id):
            return None
        return {
            "filename": row.filename,
            "media_type": row.media_type,
            "content_base64": row.content_base64,
        }
    finally:
        session.close()
