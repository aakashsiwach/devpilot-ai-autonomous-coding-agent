# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised AI coding agent. It retrieves repository context from a pinned GitHub commit, plans and proposes source-grounded patches, runs a structured review, waits for a human approval, executes tests in an isolated runner, and can publish a draft Pull Request.

> **Status:** The core application foundations for Phases 1–5 are merged to `main`. This implementation branch is completing Phases 6–7: durable coding/indexing workers, multi-language repository intelligence, and symbol-graph retrieval. External sandbox infrastructure and production operations still require separate deployment and security validation.

## Implemented foundations

- FastAPI APIs for repository registration, indexing, hybrid search, coding tasks, approval, testing and draft PR publication.
- Multi-language Tree-sitter parsing for Python, Java, JavaScript, TypeScript and Ruby, with PostgreSQL/pgvector indexing, SHA-256 incremental updates, syntax-aware chunks and hybrid retrieval.
- Repository symbol graph with stored definitions, import/call relationships, graph-augmented retrieval and a repository graph API.
- LangGraph planner, multi-language patch generator, Tree-sitter/AST syntax validator, reviewer and bounded revision path.
- Deterministic allowlisted test profiles for pytest, Node.js, TypeScript, Maven/Gradle, Java compilation and Ruby; the model cannot choose shell commands.
- Human approval before code execution; separate passing-test gate before draft PR creation.
- Durable task snapshots, approval-by-patch-hash records, audit events, test result/log records, artifact records, repository grants, webhook delivery deduplication and token usage records.
- PostgreSQL-backed, idempotent coding and repository-index job ledger; Celery workers use atomic leases, bounded retries and a periodic dispatcher that recovers queued work after broker/API interruptions.
- Optional PostgreSQL LangGraph checkpointer and task-resume endpoint.
- Remote sandbox client contract for an external VM/microVM service; local Docker mode remains development-only.
- Bounded failure analysis and patch regeneration; every revised patch has its approval revoked and returns to human approval before re-execution.
- GitHub App installation-token exchange with per-repository read/write scopes, OAuth PKCE login/session routes, HMAC-verified/deduplicated webhooks, and PR/check status capture.
- Optional JWT auth middleware, repository roles, CSRF validation for cookie-authenticated mutations and Redis fixed-window rate limiting.
- Optional Langfuse callbacks, token usage/cost estimation and agent metrics endpoint.

## Quick start

Requirements: Docker Engine/Desktop with Compose.

1. Copy `.env.example` to `.env`.
2. Set `OPENAI_API_KEY`.
3. Start services: `docker compose up --build`.
4. API docs: http://localhost:8000/docs
5. Frontend: http://localhost:5173

The local example enables PostgreSQL persistence, LangGraph checkpoints and the durable coding-task queue. It leaves authentication, sandbox execution, automatic repair and rate limiting disabled. Compose starts the API, Celery worker and a separate Beat scheduler. Set explicit secrets and service URLs before enabling any production feature.

Run tests: `cd backend && pytest`; lint: `cd backend && ruff check app tests`.

## Enabling the optional features

- **Persistence:** `PERSISTENCE_ENABLED=true`; `AUTO_MIGRATE=true` applies additive SQLAlchemy table creation on startup. Existing Postgres volumes are not re-run through Docker's init scripts.
- **Durable worker queue:** `TASK_QUEUE_ENABLED=true` requires `PERSISTENCE_ENABLED=true`. Coding generation and repository indexing both run as PostgreSQL-backed Celery jobs. Coding requests return HTTP 202 with a `job_id`; poll `GET /api/v1/tasks/{id}/job`. Index requests return `job_id`; poll `GET /api/v1/repositories/{id}/index/job`. Run at least one Celery worker and one Celery Beat scheduler. The database ledger is authoritative; Redis carries wake-up messages.
- **Independent reviewer:** set `REVIEWER_ENABLED=true`, `REVIEWER_BASE_URL` to a separate HTTPS OpenAI-compatible endpoint, `REVIEWER_MODEL` and a separate `REVIEWER_API_KEY`. When enabled, reviewer failures stop the workflow; there is no generator-model fallback. With the flag off, the existing same-model compatibility reviewer remains active. Evaluation/calibration of reviewer quality is still pending.
- **LangGraph resume:** `LANGGRAPH_CHECKPOINTING_ENABLED=true`; a task persisted as running can be resumed through `POST /api/v1/tasks/{id}/resume` after an interruption. Worker lease recovery may restart an interrupted generation; checkpointing remains an independent recovery mechanism.
- **Authentication:** configure a GitHub OAuth App client, callback URL, and a random `AUTH_JWT_SECRET` of at least 32 characters; then set `AUTH_REQUIRED=true`. The callback uses PKCE. Each repository requires an explicit role grant. For repositories created while authenticated, the creator is granted owner.
- **RBAC:** roles are `viewer`, `developer`, `maintainer`, `owner`. Reading needs viewer; task creation/execution needs developer; approval, rejection and PR publish need maintainer. Repository ownership remains the only role allowed to administer membership in an external operational process for now.
- **Rate limits:** set `RATE_LIMIT_ENABLED=true`; limits use Redis and fail closed if Redis is unavailable.
- **GitHub App:** configure App ID, installation ID and private key (inline PEM or mounted file). Installation tokens are short-lived and scoped to one repository and the minimum read or write permissions needed. The fine-grained PAT remains a local-development fallback.
- **Webhooks:** subscribe to `pull_request`, `pull_request_review`, `check_suite`, and `check_run`; set `GITHUB_WEBHOOK_SECRET` and the webhook URL `/api/v1/webhooks/github`. Webhooks are HMAC checked and delivery IDs are deduplicated in PostgreSQL.
- **Remote sandbox:** see [remote sandbox contract](docs/remote-sandbox-contract.md). Set `SANDBOX_ENABLED=true`, `SANDBOX_BACKEND=remote`, and configure an HTTPS endpoint plus bearer token. This repo provides only the client adapter; deploy and independently verify the VM/microVM execution service first.
- **Autonomous repair:** set `AUTO_REPAIR_ENABLED=true`; each failure can trigger at most `MAX_REPAIR_ATTEMPTS` patch-generation attempts. The agent never auto-approves or auto-runs the revision. Every changed patch returns to `waiting_approval`.
- **Langfuse and cost metrics:** install `pip install -e ".[observability]"`, configure Langfuse keys, and set the input/output cost per million tokens for the selected model. `GET /api/v1/metrics/agent` returns run, patch, test, repair and cost metrics. With auth on, only configured `ADMIN_PRINCIPAL_IDS` can view aggregate metrics.

## Important boundaries

- The external VM/microVM execution service is not included or deployed here. Local Docker socket mode is privileged and must not be used for internet-facing or multi-tenant workloads.
- OAuth/session routes and RBAC are application foundations; perform a security review, configure HTTPS/Secure cookies, provision repository grants, and integrate your identity lifecycle before production.
- Persistence and checkpointing need a live PostgreSQL deployment and a tested backup/restore procedure. Artifact bytes are currently stored in PostgreSQL; use private object storage at scale.
- Langfuse is optional. Estimated cost accuracy depends on configuring the correct model pricing; the application does not yet enforce per-task token budgets.
- Repository indexing, patch generation and syntax validation support Python, Java, JavaScript, TypeScript/TSX and Ruby. Test commands are selected from fixed profiles, never from LLM output. The local sandbox image includes language runtimes but does not dynamically install project dependencies. The remote executor must use trusted offline dependency caches for locked project dependencies; Python requirements are exact-version and SHA-256 pinned.
- Coding-task generation and repository indexing use the durable Celery queue when `TASK_QUEUE_ENABLED=true`; the synchronous/BackgroundTasks compatibility paths remain available when the flag is disabled.
- Celery delivery is at-least-once, not exactly-once. PostgreSQL idempotency keys, atomic worker leases, bounded retries and stale-lease reconciliation prevent duplicate concurrent execution. Validate recovery and throughput against deployed PostgreSQL/Redis before production.
- No live GitHub App OAuth, private-repository, webhook, PostgreSQL failover, remote guest-escape or real-repository end-to-end test is claimed by CI.

## Security

Repository content and test logs are untrusted. No credentials enter test payloads. A new patch must be reviewed and approved before execution. Draft PR publication remains a separate explicit action. See [Phase 7 repository intelligence](docs/phase-7-multilanguage-repository-intelligence.md), [ADR 0007](docs/adr/0007-multilanguage-repository-intelligence.md), [ADR 0008](docs/adr/0008-multilanguage-patching-and-test-profiles.md), [Phase 6 worker queue](docs/phase-6-durable-worker-queue.md), [ADR 0006](docs/adr/0006-durable-coding-job-queue.md), [Phase 5](docs/phase-5-production-hardening.md), [security](docs/security.md), [Phase 4](docs/phase-4-validation-github.md), and [remote sandbox contract](docs/remote-sandbox-contract.md).
