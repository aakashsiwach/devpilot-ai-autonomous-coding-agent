# API reference (v1)

Interactive OpenAPI docs are available at `/docs` while the backend is running.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Service health |
| POST | `/api/v1/repositories` | Register repository metadata |
| POST | `/api/v1/repositories/{id}/index` | Request indexing |
| GET | `/api/v1/repositories/{id}/structure` | Repository structure placeholder |
| POST | `/api/v1/tasks` | Queue task |
| GET | `/api/v1/tasks/{id}` | Task status |
| GET | `/api/v1/tasks/{id}/plan` | Task plan |
| GET | `/api/v1/tasks/{id}/diff` | Draft diff and review |
| GET | `/api/v1/tasks/{id}/events` | Server-Sent Events |
| POST | `/api/v1/tasks/{id}/run` | Run planning/draft graph |
| POST | `/api/v1/tasks/{id}/approve` | Record human approval |
| POST | `/api/v1/tasks/{id}/reject` | Reject draft |

The present API is development-only and uses an in-memory store. Authentication, persistence and background dispatch are required before multi-user deployment.
