"""Authenticated GitHub webhook receiver with delivery replay protection."""
from __future__ import annotations

import hashlib
import hmac
import json

from fastapi import APIRouter, HTTPException, Request

from app.core.config import settings
from app.models import Task, utcnow
from app.persistence import persist_task, record_webhook_delivery
from app.integrations.github_source import parse_github_url
from app.store import repositories, tasks

router = APIRouter(prefix="/api/v1/webhooks", tags=["github-webhooks"])


def _signature_valid(secret: str, body: bytes, signature: str) -> bool:
    if not signature.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={digest}", signature)


def _matches_task_repository(task: Task, payload: dict) -> bool:
    incoming = str((payload.get("repository") or {}).get("full_name") or "").lower()
    repository = repositories.get(task.repository_id)
    if not incoming or repository is None:
        return False
    try:
        expected = parse_github_url(repository.clone_url).lower()
    except ValueError:
        return False
    return incoming == expected


def _apply_event(task: Task, event_name: str, payload: dict) -> None:
    pull_request = payload.get("pull_request") or {}
    issue = payload.get("issue") or {}
    incoming_number = pull_request.get("number") or issue.get("number")
    check = payload.get("check_suite") or payload.get("check_run") or {}
    incoming_sha = check.get("head_sha")
    matches_pr = bool(task.pull_request_number and incoming_number == task.pull_request_number)
    matches_sha = bool(task.pull_request_commit_sha and incoming_sha == task.pull_request_commit_sha)
    if not (matches_pr or matches_sha):
        return
    if event_name == "pull_request":
        action = payload.get("action")
        if action in {"opened", "reopened", "synchronize", "ready_for_review", "converted_to_draft"}:
            task.pull_request_state = "open"
        elif action == "closed":
            task.pull_request_state = "merged" if pull_request.get("merged") else "closed"
    elif event_name == "pull_request_review":
        review = payload.get("review") or {}
        task.pull_request_review_state = str(review.get("state", "unknown")).lower()
    elif event_name in {"check_suite", "check_run"}:
        check = payload.get("check_suite") or payload.get("check_run") or {}
        if payload.get("action") == "completed":
            task.pull_request_checks_state = str(check.get("conclusion") or "completed").lower()
        else:
            task.pull_request_checks_state = str(check.get("status") or "queued").lower()
    else:
        return
    task.events.append({
        "step": "github_webhook",
        "status": "received",
        "message": f"GitHub {event_name} event: {payload.get('action', 'updated')}",
        "timestamp": utcnow().isoformat(),
    })
    task.updated_at = utcnow()


@router.post("/github")
async def receive_github_webhook(request: Request):
    if not settings.github_webhook_secret:
        raise HTTPException(status_code=503, detail="GitHub webhook secret is not configured")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > 2_000_000:
                raise HTTPException(status_code=413, detail="GitHub webhook payload exceeds 2 MB")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header") from exc
    body_buffer = bytearray()
    async for chunk in request.stream():
        if len(body_buffer) + len(chunk) > 2_000_000:
            raise HTTPException(status_code=413, detail="GitHub webhook payload exceeds 2 MB")
        body_buffer.extend(chunk)
    body = bytes(body_buffer)
    signature = request.headers.get("x-hub-signature-256", "")
    delivery_id = request.headers.get("x-github-delivery", "")
    event_name = request.headers.get("x-github-event", "")
    if not delivery_id or not event_name:
        raise HTTPException(status_code=400, detail="Missing GitHub delivery or event headers")
    if not _signature_valid(settings.github_webhook_secret, body, signature):
        raise HTTPException(status_code=401, detail="Invalid GitHub webhook signature")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object")
    try:
        accepted = record_webhook_delivery(
            delivery_id=delivery_id,
            event_name=event_name,
            payload=payload,
            payload_hash=hashlib.sha256(body).hexdigest(),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Webhook delivery store is unavailable") from exc
    if not accepted:
        return {"accepted": True, "duplicate": True}
    for task in tasks.values():
        if not _matches_task_repository(task, payload):
            continue
        _apply_event(task, event_name, payload)
        if task.events and task.events[-1].get("step") == "github_webhook":
            persist_task(task, actor_id="github-webhook")
    return {"accepted": True, "duplicate": False, "event": event_name}
