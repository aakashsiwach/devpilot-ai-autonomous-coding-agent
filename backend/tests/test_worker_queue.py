from fastapi.testclient import TestClient

import app.main as main_module
import app.worker.tasks as worker_tasks
from app.core.config import Settings, settings
from app.models import Repository, Task, TaskStatus
from app.store import repositories, tasks


def test_task_queue_requires_persistent_storage():
    try:
        Settings(task_queue_enabled=True, persistence_enabled=False)
    except ValueError as exc:
        assert "PERSISTENCE_ENABLED" in str(exc)
    else:
        raise AssertionError("Task queue must require durable task snapshots")


def test_worker_skips_duplicate_delivery_when_job_is_already_claimed(monkeypatch):
    monkeypatch.setattr(settings, "persistence_enabled", True)
    monkeypatch.setattr(worker_tasks, "claim_execution_job", lambda *args: None)
    monkeypatch.setattr(
        worker_tasks,
        "run_task_graph",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("duplicate must not execute")),
    )

    result = worker_tasks.execute_coding_job.run("job-duplicate")

    assert result == {"job_id": "job-duplicate", "status": "not_claimed"}


def test_worker_persists_reviewed_patch_and_waits_for_human_approval(monkeypatch):
    task = Task(repository_id="repo-1", description="Implement a safe parsing helper")
    repository = Repository(
        id="repo-1",
        name="sample",
        clone_url="https://github.com/example/sample",
        indexed=True,
        index_status="indexed",
        indexed_commit_sha="a" * 40,
    )
    monkeypatch.setattr(settings, "persistence_enabled", True)
    monkeypatch.setattr(
        worker_tasks,
        "claim_execution_job",
        lambda job_id, worker_id: {
            "job_id": job_id,
            "task_id": task.id,
            "job_type": "coding_task",
            "payload": {"indexed_commit_sha": "a" * 40},
            "attempts": 1,
            "max_attempts": 3,
        },
    )
    monkeypatch.setattr(worker_tasks, "load_task", lambda task_id: task)
    monkeypatch.setattr(worker_tasks, "load_repository", lambda repository_id: repository)
    monkeypatch.setattr(
        worker_tasks,
        "run_task_graph",
        lambda **kwargs: {
            "plan": {"steps": ["implement"]},
            "diff": "--- a/app.py\n+++ b/app.py\n",
            "changes": [{"path": "app.py", "content": "def parse():\n    return True\n"}],
            "review": {"approved": True},
            "review_approved": True,
            "revision_count": 0,
            "usage_metrics": {"total_tokens": 15},
            "retrieved_paths": ["app.py"],
            "errors": [],
        },
    )
    persisted = []
    monkeypatch.setattr(worker_tasks, "persist_task", lambda task, actor_id=None: persisted.append(task.status))
    monkeypatch.setattr(worker_tasks, "complete_execution_job", lambda *args: True)

    result = worker_tasks.execute_coding_job.run("job-success")

    assert result["status"] == str(TaskStatus.WAITING_APPROVAL)
    assert task.status == TaskStatus.WAITING_APPROVAL
    assert task.review_approved is True
    assert task.base_commit_sha == "a" * 40
    assert task.patch_files[0]["path"] == "app.py"
    assert persisted == [TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL]


def test_worker_schedules_retry_for_transient_execution_exception(monkeypatch):
    task = Task(repository_id="repo-1", description="Implement a safe parsing helper")
    repository = Repository(
        id="repo-1",
        name="sample",
        clone_url="https://github.com/example/sample",
        indexed=True,
        index_status="indexed",
        indexed_commit_sha="a" * 40,
    )
    monkeypatch.setattr(settings, "persistence_enabled", True)
    monkeypatch.setattr(
        worker_tasks,
        "claim_execution_job",
        lambda job_id, worker_id: {
            "job_id": job_id,
            "task_id": task.id,
            "job_type": "coding_task",
            "payload": {"indexed_commit_sha": "a" * 40},
            "attempts": 1,
            "max_attempts": 3,
        },
    )
    monkeypatch.setattr(worker_tasks, "load_task", lambda task_id: task)
    monkeypatch.setattr(worker_tasks, "load_repository", lambda repository_id: repository)
    monkeypatch.setattr(
        worker_tasks,
        "run_task_graph",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("temporary database outage")),
    )
    monkeypatch.setattr(worker_tasks, "retry_or_fail_execution_job", lambda *args: True)
    monkeypatch.setattr(worker_tasks, "persist_task", lambda *args, **kwargs: None)

    result = worker_tasks.execute_coding_job.run("job-retry")

    assert result["status"] == "retry_scheduled"
    assert task.status == TaskStatus.RUNNING
    assert any(event["status"] == "retry_scheduled" for event in task.events)


def test_task_run_endpoint_durably_queues_without_running_graph(monkeypatch):
    repositories.clear()
    tasks.clear()
    repository = Repository(
        id="repo-queue",
        name="sample",
        clone_url="https://github.com/example/sample",
        indexed=True,
        index_status="indexed",
        indexed_commit_sha="b" * 40,
    )
    task = Task(
        repository_id=repository.id,
        description="Implement a safe parsing helper",
        status=TaskStatus.QUEUED,
    )
    repositories[repository.id] = repository
    tasks[task.id] = task

    monkeypatch.setattr(main_module.settings, "task_queue_enabled", True)
    monkeypatch.setattr(main_module.settings, "persistence_enabled", True)
    monkeypatch.setattr(main_module, "load_task", lambda task_id: None)
    monkeypatch.setattr(main_module, "persist_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        main_module,
        "enqueue_execution_job",
        lambda *args, **kwargs: {"job_id": "job-123", "status": "queued", "created": True},
    )
    monkeypatch.setattr(
        main_module,
        "run_task_graph",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("API must not execute graph")),
    )

    client = TestClient(main_module.app)
    response = client.post(f"/api/v1/tasks/{task.id}/run")

    assert response.status_code == 202
    assert response.json()["job_id"] == "job-123"
    assert response.json()["status"] == "queued"
    assert task.status == TaskStatus.QUEUED


def test_duplicate_run_returns_existing_job_for_running_task(monkeypatch):
    repositories.clear()
    tasks.clear()
    repository = Repository(
        id="repo-duplicate",
        name="sample",
        clone_url="https://github.com/example/sample",
        indexed=True,
        index_status="indexed",
        indexed_commit_sha="c" * 40,
    )
    task = Task(
        repository_id=repository.id,
        description="Implement a safe parsing helper",
        status=TaskStatus.RUNNING,
    )
    repositories[repository.id] = repository
    tasks[task.id] = task

    monkeypatch.setattr(main_module.settings, "task_queue_enabled", True)
    monkeypatch.setattr(main_module.settings, "persistence_enabled", True)
    monkeypatch.setattr(main_module, "load_task", lambda task_id: None)
    monkeypatch.setattr(main_module, "persist_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        main_module,
        "get_execution_job_for_task",
        lambda task_id: {
            "job_id": "job-existing",
            "task_id": task_id,
            "status": "running",
        },
    )
    monkeypatch.setattr(
        main_module,
        "run_task_graph",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("duplicate request must not rerun")),
    )

    client = TestClient(main_module.app)
    response = client.post(f"/api/v1/tasks/{task.id}/run")

    assert response.status_code == 202
    assert response.json()["job_id"] == "job-existing"
    assert response.json()["status"] == "running"


def test_repository_index_worker_executes_indexer_and_persists_status(monkeypatch):
    repository = Repository(
        id="repo-index-worker",
        name="sample",
        clone_url="https://github.com/example/sample",
        index_status="queued",
    )
    monkeypatch.setattr(settings, "persistence_enabled", True)
    monkeypatch.setattr(
        worker_tasks,
        "claim_execution_job",
        lambda job_id, worker_id: {
            "job_id": job_id,
            "task_id": None,
            "repository_id": repository.id,
            "job_type": "repository_index",
            "payload": {"branch": "main"},
            "attempts": 1,
            "max_attempts": 3,
        },
    )
    monkeypatch.setattr(worker_tasks, "load_repository", lambda repository_id: repository)
    monkeypatch.setattr(
        worker_tasks,
        "run_repository_index",
        lambda repository_id, clone_url, branch: {
            "commit_sha": "d" * 40,
            "files_seen": 12,
            "indexed_chunks_total": 47,
        },
    )
    persisted = []
    monkeypatch.setattr(
        worker_tasks,
        "persist_repository",
        lambda value: persisted.append(value.index_status),
    )
    monkeypatch.setattr(worker_tasks, "complete_execution_job", lambda *args: True)

    result = worker_tasks.execute_coding_job.run("job-index-success")

    assert result["status"] == "indexed"
    assert repository.index_status == "indexed"
    assert repository.indexed_commit_sha == "d" * 40
    assert repository.indexed_file_count == 12
    assert repository.indexed_chunk_count == 47
    assert persisted == ["indexing", "indexed"]


def test_repository_index_api_creates_durable_job(monkeypatch):
    repositories.clear()
    tasks.clear()
    repository = Repository(
        id="repo-index-api",
        name="sample",
        clone_url="https://github.com/example/sample",
        index_status="pending",
    )
    repositories[repository.id] = repository

    monkeypatch.setattr(main_module.settings, "task_queue_enabled", True)
    monkeypatch.setattr(main_module.settings, "persistence_enabled", True)
    monkeypatch.setattr(main_module, "load_repository", lambda repository_id: None)
    monkeypatch.setattr(main_module, "persist_repository", lambda value: None)
    monkeypatch.setattr(main_module, "get_execution_job_for_repository", lambda repository_id: None)
    monkeypatch.setattr(
        main_module,
        "enqueue_execution_job",
        lambda **kwargs: {
            "job_id": "job-index-api",
            "job_type": "repository_index",
            "status": "queued",
            "repository_id": repository.id,
        },
    )

    client = TestClient(main_module.app)
    response = client.post(f"/api/v1/repositories/{repository.id}/index")

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["job_id"] == "job-index-api"
    assert repository.index_status == "queued"
