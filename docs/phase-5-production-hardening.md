# Phase 5 — Production-hardening application layer

This phase adds application-side building blocks for durable workflow recovery, external sandbox execution, reviewed repair, GitHub App lifecycle, identity/RBAC, and AI observability. It deliberately does not claim that a production VM/microVM cluster, cloud secrets, OAuth client, GitHub App installation, PostgreSQL backup system or Langfuse project has been provisioned.

## 1. Persistent workflow state

When `PERSISTENCE_ENABLED=true`, task state snapshots and task audit events are persisted to PostgreSQL. Approval records are bound to a SHA-256 hash of the approved diff, so approving one patch version does not authorize a different patch. Test results include bounded stdout/stderr and execution metadata. Artifact content is content-addressed and linked to its task.

When `LANGGRAPH_CHECKPOINTING_ENABLED=true`, LangGraph uses `PostgresSaver` with the task ID as its checkpoint thread ID. A task left in `running` after an API interruption can be resumed through:

`POST /api/v1/tasks/{task_id}/resume`

Before enabling this in production, configure database connection pooling, encryption at rest, backup/restore, least-privilege DB users and retention. The Phase 6 implementation moves coding-task generation to a PostgreSQL-backed idempotent Celery queue when `TASK_QUEUE_ENABLED=true`. Repository indexing remains on FastAPI `BackgroundTasks`; run the queue crash/recovery, failover, load and restore tests in the target deployment before horizontal scaling.

## 2. Remote sandbox

`SANDBOX_BACKEND=remote` selects the HTTPS `RemoteSandboxRunner`. It sends a bounded workspace and a fixed pytest command to `POST /v1/execute` with a bearer token. It validates paths, file/total sizes, timeout/resource hints, response shape, log length and artifact size/name.

The remote adapter parses requirements*.txt manifests and accepts only exact == version pins with SHA-256 hashes; direct URLs, VCS, markers, extras, index options, nested includes and editable installs are rejected before the network call. It sends the normalized dependency profile and digest separately from source files. The external executor must resolve every package from a prebuilt trusted wheelhouse, install only binary wheels with hash checking and no index/network access, and never build source distributions inside a job.

The remote service is not included. Deploy an independently isolated VM/microVM service and enforce all limits outside the guest before enabling it. The service contract, sample JSON and required executor-side controls are in [remote-sandbox-contract.md](remote-sandbox-contract.md). The local Docker socket runner remains a trusted development option only.

Execution result and logs are saved with the task; artifacts are persisted to PostgreSQL and exposed via task-scoped listing/download routes. For high-volume production use, store artifact bytes in encrypted private object storage and retain metadata/checksums in PostgreSQL.

## 3. Bounded autonomous repair

When both `AUTO_REPAIR_ENABLED=true` and task-level `auto_repair=true`, a failed test can trigger at most `MAX_REPAIR_ATTEMPTS` patch-generation attempts. The repair prompt includes only bounded test logs, labeled as untrusted diagnostic data. It retains the original task as the retrieval query and passes failure evidence separately into patch generation.

A generated repair must pass the normal patch validator and AI review. The implementation clears the prior approval timestamp/comment, resets publish metadata and enters `waiting_approval`. The next `/execute` request is rejected until a human approves this exact revised diff. The agent never automatically approves or executes its own repair.

## 4. GitHub App and webhooks

When a GitHub App is configured, DevPilot exchanges an App JWT for short-lived installation tokens scoped to the requested repository and minimal permissions:
- Repository read: `metadata:read`, `contents:read`.
- Publish: `metadata:read`, `contents:write`, `pull_requests:write`.

A fine-grained PAT remains as a local-development fallback. The writer checks repository push permission and reports branch-protection status; a permission-limited 403 is reported as `unknown`, not misrepresented as unprotected.

The webhook route validates `X-Hub-Signature-256`, persists delivery IDs for replay deduplication and updates matching PR lifecycle, review and check statuses. Subscribe the GitHub App to `pull_request`, `pull_request_review`, `check_suite`, and `check_run`. Configure the callback URL and webhook secret outside the repository.

## 5. Identity and repository roles

GitHub OAuth authorization uses a random state cookie and PKCE S256. The callback creates a short-lived, signed JWT session cookie. Cookie-authenticated mutating requests need the CSRF cookie value echoed in `X-DevPilot-CSRF`.

When `AUTH_REQUIRED=true`, authentication is enforced for API routes and the persistence setting must also be enabled. Repository roles are:
- `viewer`: read repository/task information.
- `developer`: create and run tasks, including test execution and resume.
- `maintainer`: approve/reject patches and publish draft PRs.
- `owner`: highest repository role.

A repository creator receives owner at registration. Existing repositories need explicit grants; use a trusted operator migration path until a membership-management API/UI exists. Rate limiting is optional, Redis-backed and fails closed when enabled.

## 6. Evaluation and observability

Langfuse callback tracing is enabled when public/secret keys are configured and the optional dependency is installed. Usage callback collection records input/output/total tokens. Cost is an estimate based on configured per-million-token input/output prices for the active model.

`GET /api/v1/metrics/agent` returns task count, reviewed patch count, test-run pass rate, patch success rate, repair attempts, token usage and estimated cost. With auth required, only IDs in `ADMIN_PRINCIPAL_IDS` can read aggregate metrics.

Still needed: model-specific pricing automation, per-task budget enforcement, alerting/dashboards, labeled code-generation benchmarks, offline regression suites, human feedback capture and operational SLOs.

## Local setup

1. Copy `.env.example` to `.env`.
2. Set OpenAI credentials and start Compose. The sample configuration enables PostgreSQL persistence and checkpointing, but leaves auth, sandbox, repair and rate limiting off.
3. Configure GitHub App and OAuth credentials before enabling their flows.
4. Deploy the remote runner before setting `SANDBOX_BACKEND=remote` and `SANDBOX_ENABLED=true`.
5. Install Langfuse optional dependencies and configure keys/prices before expecting traces/cost estimates.

Use [API reference](api.md), [security checklist](security.md), and [implementation plan](implementation-plan.md) for endpoint behavior and remaining work.
