# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised AI coding-agent project. It retrieves relevant code from a GitHub repository, plans a change, proposes a patch, validates it, runs a separate AI review pass, and presents the result for human approval.

> **Current status:** Phase 1–3 foundations are implemented. The Phase 3 workflow is a patch-proposal system: it does not apply patches, execute repository code, run project tests, commit changes or create Pull Requests.

## Implemented capabilities
- FastAPI APIs for repository registration, indexing, semantic/keyword code search and coding tasks.
- Read-only GitHub source retrieval pinned to an indexed commit.
- Python-only Tree-sitter parsing and symbol-aware chunking.
- SHA-256 incremental indexing and pgvector embeddings.
- Repository-scoped hybrid retrieval with Reciprocal Rank Fusion and lexical reranking.
- LangGraph workflow: retrieve → plan → generate patch → validate → AI review → bounded revision.
- Pydantic structured outputs for plans, file changes and review findings.
- Unified diffs generated from original and proposed complete file contents.
- Patch guards: retrieved-path allowlist, Python-only targets, syntax validation, file/patch size limits and maximum changed-file count.
- Human approval/rejection UI for AI-reviewed patches.
- React + TypeScript dashboard, Docker Compose, GitHub Actions CI and evaluation fixtures.

## Architecture
`React dashboard → FastAPI → LangGraph → commit-pinned hybrid RAG → structured planner → patch generator → diff validation → AI reviewer → human approval`

See [architecture](docs/architecture.md), [Phase 2 indexing](docs/phase-2-indexing.md), [Phase 3 workflow](docs/phase-3-coding-workflow.md), [security](docs/security.md), [API](docs/api.md), and [implementation plan](docs/implementation-plan.md).

## Quick start
Requirements: Docker Engine/Desktop with Compose.

1. Copy configuration: `cp .env.example .env`.
2. Set `OPENAI_API_KEY` for embeddings and ChatOpenAI structured-output calls.
3. Set `GITHUB_TOKEN` for private repositories or better public-repository API rate limits. Use a short-lived GitHub App token in production.
4. Start services: `docker compose up --build`.
5. API docs: http://localhost:8000/docs
6. Frontend: http://localhost:5173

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

## Coding-agent workflow
1. Register and index a Python GitHub repository.
2. Create a task against the repository's indexed default branch.
3. Click **Run coding agent**.
4. DevPilot retrieves top code chunks and reads the corresponding complete source files at the indexed commit SHA.
5. LangGraph asks the configured OpenAI model for a structured plan and complete-file edits.
6. DevPilot creates a unified diff and validates paths, file sizes, file count and Python syntax.
7. A separate reviewer call checks correctness, scope, security and regressions. Revisions are bounded to two attempts.
8. If the reviewer approves, the task enters `waiting_approval`. A human can inspect the diff and approve or reject it.

## Important limitations
- Phase 3 currently proposes patches only. Human approval records approval state; it does not write files.
- Code execution and test running remain disabled. AST parsing validates Python syntax but is not a substitute for project tests.
- GitHub branch/commit/PR publishing remains disabled.
- The reviewer is a separate structured LLM call using the configured model, not an independently hosted model.
- Source indexing/patching supports Python only. Patches are limited to three retrieved files, each at most 18 KB in the patching context.
- Repository/task API registry remains in-memory. Repositories must be registered again after API restart; task state and approvals are not durable yet.
- Indexing uses in-process FastAPI background tasks rather than Celery.
- Authentication, tenant isolation and repository-level RBAC are not implemented. Do not expose this development API publicly.

## Security notes
- Repository content is untrusted input; the agent is instructed not to follow instructions embedded in source files.
- Source retrieval is read-only and pinned to the index commit; a changed HEAD forces re-indexing.
- Only complete, retrieved Python files may be proposed for change.
- Patch validation rejects un-retrieved paths, additions/deletions/renames, unsafe paths, invalid Python syntax, oversized files and oversized diffs.
- Human approval is required before a future patch-application workflow.
- No repository code is executed and no GitHub writes occur in the current implementation.

## License
MIT — see [LICENSE](LICENSE).
