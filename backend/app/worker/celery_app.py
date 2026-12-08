"""Celery worker and singleton beat scheduler configuration."""
from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "devpilot",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=840,
    task_time_limit=900,
    beat_schedule={
        "dispatch-durable-execution-jobs": {
            "task": "devpilot.dispatch_pending_execution_jobs",
            "schedule": settings.worker_dispatch_interval_seconds,
        },
    },
)


@celery_app.task(name="devpilot.health_check")
def health_check() -> str:
    return "worker-ready"
