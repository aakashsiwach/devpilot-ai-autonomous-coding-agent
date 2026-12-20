# API reference (v1)

Interactive OpenAPI docs are available at `/docs` while the backend is running.

## Core resources

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Health plus persistence, checkpoint, auth and sandbox config flags |
| POST | `/api/v1/repositories` | Register a GitHub HTTPS repository |
| POST | `/api/v1/repositories/{id}/index` | Queue source indexing (durable Celery job when enabled) |
| GET | `/api/v1/repositories/{id}/index/job` | Repository-index job state and retry metadata |
| GET | `/api/v1/repositories/{id}/index` | Index status and indexed commit |
| GET | `/api/v1/repositories/{id}/structure` | Indexed file list |
| GET | `/api/v1/repositories/{id}/graph` | Repository symbol nodes and import/call edges |
| POST | `/api/v1/repositories/{id}/search` | Hybrid semantic + lexical search |
| POST | `/api/v1/tasks` | Create a coding task; supports `auto_test` and `auto_repair` |
| GET | `/api/v1/tasks/{id}` | Task status and state |
| GET | `/api/v1/tasks/{id}/plan` | Task plan |
| GET | `/api/v1/tasks/{id}/diff` | Diff, AI review, approval, execution, artifact and PR status |
| GET | `/api/v1/tasks/{id}/events` | Server-Sent Events |
| POST | `/api/v1/tasks/{id}/run` | Queue patch generation and review (HTTP 202 when durable queue is enabled) |
| GET | `/api/v1/tasks/{id}/job` | Durable coding-job state, attempts and last error |
| POST | `/api/v1/tasks/{id}/approve` | Explicit human approval for the current patch |
| POST | `/api/v1/tasks/{id}/reject` | Reject the current proposed patch |
| POST | `/api/v1/tasks/{id}/execute` | Revalidate and execute the human-approved patch |
| POST | `/api/v1/tasks/{id}/resume` | Resume an interrupted durable LangGraph workflow |
| POST | `/api/v1/tasks/{id}/publish` | Create a draft PR after a passing test result |
| GET | `/api/v1/tasks/{id}/artifacts` | List task execution artifacts |
| GET | `/api/v1/tasks/{id}/artifacts/{artifact_id}` | Download a task-scoped artifact |
| GET | `/api/v1/metrics/agent` | Aggregate patch/test/repair/token/cost metrics |

## Authentication and integration routes

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/auth/github/start` | Start GitHub OAuth authorization-code + PKCE |
| GET | `/api/v1/auth/github/callback` | Exchange authorization code and issue signed session cookie |
| GET | `/api/v1/auth/me` | Return current session identity |
| POST | `/api/v1/auth/logout` | Clear browser session cookie |
| POST | `/api/v1/webhooks/github` | Receive HMAC-verified GitHub webhooks |

When `AUTH_REQUIRED=true`, API routes require a bearer token or session cookie. Cookie-authenticated mutations also require `X-DevPilot-CSRF` to match the non-HttpOnly `devpilot_csrf` cookie. Roles are `viewer`, `developer`, `maintainer` and `owner`. Repository grants are stored in PostgreSQL. Configure HTTPS and `AUTH_COOKIE_SECURE=true` outside local development.

## Coding workflow

1. Register and index a repository. Coding tasks are pinned to the indexed default-branch commit.
2. Create a task and call `POST /run`. With `TASK_QUEUE_ENABLED=true`, the API stores a PostgreSQL job and returns HTTP 202 plus `job_id`; Celery workers perform retrieval, planning, patch generation, validation and AI review. Poll `GET /job` and the task resource. With the flag disabled, the legacy synchronous path remains available.
3. Review the diff and call `POST /approve`.
4. Call `POST /execute`. It reconstructs and checks the patch against the pinned source commit, then runs tests in the selected sandbox.
5. If the tests fail and automatic repair is enabled, the agent can produce another validated/AI-reviewed patch. The old approval is revoked and the task returns to `waiting_approval`. Do not call execute until a human approves that revision.
6. If tests pass, call `POST /publish` to create a task branch and draft PR. It does not merge the PR or write to the default branch.

## Persistence and resume

Set `PERSISTENCE_ENABLED=true` and run `python -m app.db_migrate` (or use `AUTO_MIGRATE=true` for local development). Task snapshots, approval hashes, audit events, test logs/results, token usage and artifacts are persisted to PostgreSQL. LangGraph checkpointing is independently enabled with `LANGGRAPH_CHECKPOINTING_ENABLED=true`; PostgresSaver creates its checkpoint tables on first use. After a process interruption, a task whose last persisted state is `running` can be resumed with `POST /resume`.

## Durable task queue

Enable `TASK_QUEUE_ENABLED=true` together with `PERSISTENCE_ENABLED=true`. This queues both coding generation and repository indexing. Run one Celery Beat scheduler and one or more Celery workers. The PostgreSQL execution-job ledger is authoritative; Redis messages are wake-up signals and can be republished after the configured dispatch retry interval. Job claims use atomic leases, duplicate messages that cannot acquire the lease are ignored, and transient worker exceptions are retried with bounded backoff. A stale job that exhausts its attempts is reconciled to a failed task state.

The queue uses one durable job ledger for both coding-task generation and repository indexing. Repository indexing can be inspected with `GET /api/v1/repositories/{id}/index/job`. The queue provides at-least-once delivery with idempotent job claims; it does not promise exactly-once model invocation. A worker crash during model generation can cause a generation retry after lease expiry. The task's human-approval and separate test/publish gates are unchanged.

## Sandbox

The local Docker sandbox remains a development mode. Set `SANDBOX_BACKEND=remote` and configure an HTTPS endpoint and bearer token to use the remote runner adapter. The remote executor itself must be deployed separately. Repository indexing now understands Python, Java, JavaScript, TypeScript and Ruby source and stores symbol/reference graph records. The current code patcher still modifies Python files only; other language chunks are context-only. See [remote sandbox contract](remote-sandbox-contract.md).
