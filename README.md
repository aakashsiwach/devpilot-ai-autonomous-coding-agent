# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised coding-agent starter project. It connects to a source repository, indexes code, plans a change, drafts a patch, validates it, and prepares a reviewable result.

> **Status:** Engineering starter / MVP scaffold. External services (GitHub OAuth/App, OpenAI, Langfuse, managed Postgres/Redis and production sandbox infrastructure) require configuration. Do not use this scaffold to execute untrusted code in a shared production host.

## MVP capabilities
- FastAPI service with health, project, repository, task, diff and approval endpoints.
- LangGraph workflow with explicit planning, retrieval, patch drafting, review and approval checkpoints.
- Tree-sitter based Python symbol extraction (with a safe fallback when the parser is unavailable).
- Embedding/retrieval interfaces and PostgreSQL + pgvector schema.
- Background worker boundary using Celery and Redis.
- Docker execution adapter with conservative defaults and clear production hardening requirements.
- React + TypeScript dashboard shell with task submission and status display.
- Docker Compose, GitHub Actions CI, evaluation fixtures and architecture/security docs.

## Architecture
`React UI → FastAPI → Celery/Redis → LangGraph → Repository index (Tree-sitter + pgvector) → Patch review → Human approval → Isolated test runner → PR adapter`

See [architecture](docs/architecture.md), [security](docs/security.md), and [implementation plan](docs/implementation-plan.md).

## Quick start
Requirements: Docker Desktop / Docker Engine with Compose.

1. Copy environment configuration:
   ```bash
   cp .env.example .env
   ```
2. Set `OPENAI_API_KEY` if you want live LLM calls. The API can start without it; task execution reports a clear configuration error for model-dependent actions.
3. Start services:
   ```bash
   docker compose up --build
   ```
4. API docs: http://localhost:8000/docs
5. Frontend: http://localhost:5173

Run backend locally:
```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Run tests:
```bash
cd backend && pytest
```

## Configuration
See [.env.example](.env.example). Never commit `.env`, GitHub tokens, model keys, repository credentials, or production logs.

## API overview
- `GET /api/v1/health`
- `POST /api/v1/repositories`
- `POST /api/v1/repositories/{repository_id}/index`
- `GET /api/v1/repositories/{repository_id}/structure`
- `POST /api/v1/tasks`
- `GET /api/v1/tasks/{task_id}`
- `GET /api/v1/tasks/{task_id}/events` (SSE)
- `GET /api/v1/tasks/{task_id}/diff`
- `POST /api/v1/tasks/{task_id}/approve`
- `POST /api/v1/tasks/{task_id}/reject`

The API currently uses an in-memory development store. Replace it with the SQLAlchemy persistence layer before multi-worker or production use.

## Security notes
- The included runner is an adapter boundary, not a hardened hostile-code sandbox.
- Keep network access disabled for code execution; use ephemeral isolated workers/VMs for untrusted code.
- Use short-lived, least-privilege GitHub App installation tokens.
- Store secrets in a secret manager; never place secrets in prompts or agent state.
- Human approval is mandatory before any write/push action.
- Apply repository allowlists, per-user authorization, rate limits, quotas, timeouts and audit logging.

## Project structure
```
backend/       FastAPI, LangGraph, indexing, sandbox and tests
frontend/      React + TypeScript dashboard
infrastructure Docker Compose and container definitions
evaluation/    benchmark tasks and measurement harness
docs/          architecture, API, security and delivery plan
.github/       CI workflow
```

## Development status
This repository is a working foundation, not a claim of a fully autonomous production coding agent. See [TODO](docs/implementation-plan.md) for phased completion and validation gates.

## License
MIT — see [LICENSE](LICENSE).
