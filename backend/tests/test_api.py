from fastapi.testclient import TestClient

from app.main import app
from app.store import repositories, tasks


def setup_function():
    repositories.clear()
    tasks.clear()


def test_health():
    response = TestClient(app).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_repository_and_task():
    client = TestClient(app)
    repo = client.post("/api/v1/repositories", json={
        "name": "sample",
        "clone_url": "https://github.com/example/sample",
    })
    assert repo.status_code == 201
    assert repo.json()["index_status"] == "pending"
    task = client.post("/api/v1/tasks", json={
        "repository_id": repo.json()["id"],
        "description": "Fix expired token validation in authentication middleware",
    })
    assert task.status_code == 202
    assert task.json()["status"] == "queued"


def test_repository_requires_github_https_url():
    client = TestClient(app)
    response = client.post("/api/v1/repositories", json={
        "name": "unsafe",
        "clone_url": "https://attacker.example/owner/repo",
    })
    assert response.status_code == 422


def test_task_requires_existing_repository():
    response = TestClient(app).post("/api/v1/tasks", json={
        "repository_id": "missing",
        "description": "Fix expired token validation in authentication middleware",
    })
    assert response.status_code == 404
