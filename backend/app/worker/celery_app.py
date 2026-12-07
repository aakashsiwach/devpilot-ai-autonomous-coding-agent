from celery import Celery
from app.core.config import settings

celery_app = Celery("devpilot", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    broker_connection_retry_on_startup=True,
)

@celery_app.task(name="devpilot.health_check")
def health_check() -> str:
    return "worker-ready"
