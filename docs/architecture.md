# Architecture

## Runtime components
1. **React dashboard** submits tasks and displays agent events, diffs and test output.
2. **FastAPI** validates requests and enforces user/project/repository authorization.
3. **Celery + Redis** runs indexing and coding jobs outside API request workers.
4. **LangGraph** coordinates typed state transitions: plan → retrieve → draft → review → approval → test → PR.
5. **Repository intelligence** parses source with Tree-sitter; chunks preserve symbols and line ranges; retrieval combines lexical and vector search.
6. **PostgreSQL + pgvector** stores users, projects, repository metadata, chunks, tasks and execution records.
7. **Sandbox provider** runs tests in disposable isolated compute.
8. **GitHub App adapter** creates branches/PRs only after explicit approval.
9. **Langfuse** records model traces, latency, token usage, feedback and evaluation metadata.

## Workflow invariants
- Every operation is scoped to a tenant and repository.
- A task pins a base commit SHA; indexing and diffs reference that version.
- Model output is structured; diffs are parsed and validated before application.
- Tool calls are allowlisted, typed, bounded and audited.
- No write operation occurs before explicit human approval.
- Retry count, token budget, time and sandbox resources are bounded.
- Workflow checkpoints support safe resume after transient failures.

## Production deployment
Run API, queue workers and sandbox workers as separate services. Use managed Postgres/Redis, private networking, a secret manager, object storage, centralized logs and per-tenant quotas. Treat sandbox capacity as a separately scalable, security-sensitive workload.
