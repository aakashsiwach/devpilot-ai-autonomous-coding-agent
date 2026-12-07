# API reference (v1)

Interactive OpenAPI docs are available at `/docs` while the backend is running.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Service health |
| POST | `/api/v1/repositories` | Register a GitHub HTTPS repository URL |
| POST | `/api/v1/repositories/{id}/index` | Start background indexing |
| GET | `/api/v1/repositories/{id}/index` | Read indexing status, commit and file/chunk counts |
| GET | `/api/v1/repositories/{id}/structure` | List indexed source files |
| POST | `/api/v1/repositories/{id}/search` | Hybrid semantic + lexical code search |
| POST | `/api/v1/tasks` | Queue coding task |
| GET | `/api/v1/tasks/{id}` | Task status |
| GET | `/api/v1/tasks/{id}/plan` | Task plan |
| GET | `/api/v1/tasks/{id}/diff` | Draft diff and review |
| GET | `/api/v1/tasks/{id}/events` | Server-Sent Events |
| POST | `/api/v1/tasks/{id}/run` | Run planning/draft graph |
| POST | `/api/v1/tasks/{id}/approve` | Record human approval |
| POST | `/api/v1/tasks/{id}/reject` | Reject draft |

## Index flow

Register:
```json
{
  "name": "my-service",
  "clone_url": "https://github.com/owner/my-service",
  "default_branch": "main"
}
```

Start index:
```http
POST /api/v1/repositories/{repository_id}/index
```

Search:
```json
{
  "query": "JWT expiry validation middleware",
  "limit": 8
}
```

Search returns source path, symbol, line range, RRF/rerank score and retrieval methods (dense and/or lexical).

## Important limitations
- Repository registration is currently in-memory; after API restart, register it again using the same ID is not supported yet. Index metadata and code chunks are persisted to PostgreSQL.
- Indexing supports Python only and requires Postgres with pgvector plus an OpenAI embedding key if there are source chunks to embed.
- The index endpoint currently uses a FastAPI background task in the API process. Move it to Celery before production.
- Authentication and repository-level RBAC are not yet implemented; do not expose this development API publicly.
