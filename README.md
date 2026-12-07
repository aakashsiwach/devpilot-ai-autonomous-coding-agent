# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised coding-agent starter project. Its intended workflow is to understand a repository, investigate an issue, draft a change, validate it, and prepare a reviewable Pull Request.

> **Current status:** Foundation scaffold. The API, LangGraph skeleton, Python parser, frontend shell, database schema, worker boundary, CI and documentation are included. Repository cloning/indexing, live LLM patch generation, persistent task state, sandbox execution and GitHub write operations still need implementation and credentials.

## Included
- FastAPI API skeleton for repositories, tasks, events, diffs and approval.
- LangGraph state graph with planner, retrieval, patch and review nodes.
- Tree-sitter Python symbol parser.
- PostgreSQL + pgvector schema and retrieval interface.
- Celery + Redis worker configuration.
- Explicit sandbox and GitHub integration boundaries (execution/writes disabled).
- React + TypeScript dashboard.
- Docker Compose, GitHub Actions CI, security/architecture docs and evaluation fixtures.

## Architecture
`React UI → FastAPI → Celery/Redis → LangGraph → Repository index (Tree-sitter + pgvector) → Patch review → Human approval → Isolated test runner → GitHub PR adapter`

See [architecture](docs/architecture.md), [security](docs/security.md), [API](docs/api.md), and [implementation plan](docs/implementation-plan.md).

## Quick start
Requirements: Docker Engine/Desktop with Compose.

1. Copy environment configuration:
   ```bash
   cp .env.example .env
   ```
2. Optionally set `OPENAI_API_KEY` for future model integration. The current graph does not yet call an LLM.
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

## API overview
- `GET /api/v1/health`
- `POST /api/v1/repositories`
- `POST /api/v1/repositories/{repository_id}/index`
- `GET /api/v1/repositories/{repository_id}/structure`
- `POST /api/v1/tasks`
- `GET /api/v1/tasks/{task_id}`
- `GET /api/v1/tasks/{task_id}/events` (SSE)
- `GET /api/v1/tasks/{task_id}/diff`
- `POST /api/v1/tasks/{task_id}/run`
- `POST /api/v1/tasks/{task_id}/approve`
- `POST /api/v1/tasks/{task_id}/reject`

The API currently uses an in-memory development store. The graph returns a planning outline but deliberately does not fabricate patches. As a result, tasks fail safely rather than requesting approval for an empty diff.

## Security notes
- The included runner is an interface, not a hardened hostile-code sandbox; it intentionally refuses to execute code.
- Use ephemeral isolated VMs/microVMs for untrusted code, with network egress denied by default.
- Use short-lived, least-privilege GitHub App installation tokens.
- Store secrets in a secret manager; never place secrets in prompts or agent state.
- Human approval is mandatory before any write/push action.
- Apply repository allowlists, per-user authorization, rate limits, quotas, timeouts and audit logging.

## Project structure
```
backend/       FastAPI, LangGraph, indexing, sandbox and tests
frontend/      React + TypeScript dashboard
evaluation/    benchmark tasks and measurement notes
docs/          architecture, API, security and delivery plan
.github/       CI workflow
```

## License
MIT — see [LICENSE](LICENSE).
