# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised AI coding agent. It retrieves repository context from a pinned GitHub commit, plans and proposes source-grounded patches, runs a structured review, waits for a human approval, executes tests in an isolated runner, and can publish a draft Pull Request.

> **Status:** Phases 1–4 are merged to `main`. Phase 5 is under implementation on `feat/phase-5-production-hardening`. It adds the application-side foundations for durable state, checkpointing, remote sandbox integration, reviewed test-failure repair, GitHub App/webhook support, API authentication/RBAC, and observability. It does not provision production infrastructure or constitute a production security certification.

## Implemented foundations

- FastAPI APIs for repository registration, indexing, hybrid search, coding tasks, approval, testing and draft PR publication.
- Python Tree-sitter parsing, PostgreSQL/pgvector indexing, SHA-256 incremental update and hybrid retrieval.
- LangGraph planner, patch generator, validator, reviewer and bounded revision path.
- Human approval before code execution; separate passing-test gate before draft PR creation.
- Durable task snapshots, approval-by-patch-hash records, audit events, test result/log records, artifact records, repository grants, webhook delivery deduplication and token usage records.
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

The local example enables PostgreSQL persistence and LangGraph checkpoints, but leaves authentication, sandbox execution, automatic repair and rate limiting disabled. Set explicit secrets and service URLs before enabling any production feature.

Run tests: `cd backend && pytest`; lint: `cd backend && ruff check app tests`.

## Enabling the optional features

- **Persistence:** `PERSISTENCE_ENABLED=true`; `AUTO_MIGRATE=true` applies additive SQLAlchemy table creation on startup. Existing Postgres volumes are not re-run through Docker's init scripts.
- **LangGraph resume:** `LANGGRAPH_CHECKPOINTING_ENABLED=true`; a task persisted as running can be resumed through `POST /api/v1/tasks/{id}/resume` after an interruption.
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
- The coding workflow still supports Python source files and the Phase 3 patch-size/file-count limits. The remote adapter accepts only exact-version, SHA-256-hashed requirements*.txt manifests and forwards a normalized dependency profile; the external executor must provide a trusted offline wheelhouse and install binary wheels without network access. The local Docker runner still does not install project dependencies.
- The worker/Celery infrastructure exists, but the current API coding execution path remains synchronous. A durable queue and idempotent worker orchestration remain production follow-up work.
- No live GitHub App OAuth, private-repository, webhook, PostgreSQL failover, remote guest-escape or real-repository end-to-end test is claimed by CI.

## Security

Repository content and test logs are untrusted. No credentials enter test payloads. A new patch must be reviewed and approved before execution. Draft PR publication remains a separate explicit action. See [Phase 5](docs/phase-5-production-hardening.md), [security](docs/security.md), [Phase 4](docs/phase-4-validation-github.md), and [remote sandbox contract](docs/remote-sandbox-contract.md).
