# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised coding-agent project. Its intended workflow is to understand a repository, investigate an issue, draft a change, validate it, and prepare a reviewable Pull Request.

> **Current status:** Phase 2 repository indexing foundation is implemented. GitHub read-only source discovery, Python file filtering, Tree-sitter chunking, incremental checksum-based indexing, OpenAI embedding adapter, pgvector storage, hybrid retrieval and a code-search API are included. Live LLM patch generation, persistent API repository/task state, hardened sandbox execution and GitHub write operations are not yet implemented.

## Implemented capabilities
- FastAPI API for repository registration, indexing status, source tree, hybrid code search and coding task scaffolding.
- GitHub REST API reader using HTTPS GitHub repository URLs; no repository code is executed or checked out.
- Conservative Python-only source allowlist with path traversal, secret-name, generated-folder and file-size filtering.
- Tree-sitter symbol extraction and syntax-aware code chunking.
- Incremental file indexing using SHA-256 checksums and the source commit SHA.
- OpenAI embeddings with dimension validation and PostgreSQL + pgvector storage.
- Hybrid dense-vector + PostgreSQL full-text retrieval, Reciprocal Rank Fusion and lightweight lexical reranking.
- Celery + Redis worker boundary, React + TypeScript dashboard shell, Docker Compose, GitHub Actions CI and evaluation fixtures.

## Architecture
`React UI → FastAPI → GitHub REST API → filtered Python source → Tree-sitter chunks → embeddings → PostgreSQL/pgvector → hybrid retrieval`

See [architecture](docs/architecture.md), [Phase 2 indexing guide](docs/phase-2-indexing.md), [security](docs/security.md), [API](docs/api.md), and [implementation plan](docs/implementation-plan.md).

## Quick start
Requirements: Docker Engine/Desktop with Compose.

1. Copy configuration: `cp .env.example .env`.
2. Set `OPENAI_API_KEY` for repository embeddings. Set `GITHUB_TOKEN` for private repositories or to increase GitHub API rate limits for local development. Use short-lived GitHub App tokens in production.
3. Start services: `docker compose up --build`.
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

Run tests: `cd backend && pytest`.

## Repository indexing
1. Register a repository using `POST /api/v1/repositories` with a public GitHub HTTPS URL.
2. Start indexing using `POST /api/v1/repositories/{id}/index`.
3. Poll `GET /api/v1/repositories/{id}/index`.
4. Search indexed code using `POST /api/v1/repositories/{id}/search`.

Indexing currently supports Python files only, up to 500 eligible files per repository and 250 KB per file by default. Adjust limits carefully. The embedding schema uses 1536 dimensions to match `text-embedding-3-small`.

The API's repository/task registry is still in-memory for the current MVP. The index rows persist in Postgres, but registered repository IDs are not yet restored into the API after a restart. Add persistent CRUD/authentication before multi-user use.

## Security notes
- GitHub source retrieval is read-only and restricted to GitHub.com HTTPS URLs.
- Source files are parsed as data; no code is executed during indexing.
- Secrets, generated folders, files with unsafe paths and oversized files are excluded.
- GitHub tree truncation aborts indexing rather than silently accepting an incomplete snapshot.
- Never put tokens in prompts or commit `.env`.
- The sandbox adapter refuses to execute code; implement and review an isolated VM/microVM before enabling untrusted tests.
- GitHub write operations remain disabled pending GitHub App auth and explicit human approval.

## Project structure
```
backend/       FastAPI, LangGraph, GitHub source, RAG, indexing and tests
frontend/      React + TypeScript dashboard
evaluation/    benchmark tasks, metrics and evaluation notes
docs/          architecture, API, security and delivery plan
.github/       CI workflow
```

## License
MIT — see [LICENSE](LICENSE).
