# Security model and production checklist

## Implemented application controls

- GitHub reads and writes use a short-lived GitHub App installation token when configured; tokens are requested for one repository and the minimum read or write permissions. A fine-grained PAT remains a local fallback.
- Repository HEAD is pinned to the indexed commit before generation, apply and publication.
- Repository source, generated diffs and test logs are untrusted input. Repair prompts explicitly treat test output as diagnostic data, not instructions.
- Patch paths, file sizes, changed-file count, Python syntax and provenance are checked before execution.
- Human approval is required before test execution. A repair result clears the previous approval and returns to `waiting_approval`; the API will not execute a revision before another approval.
- Local Docker runner remains opt-in and must only be used on trusted development hosts.
- Remote sandbox client requires HTTPS, a bearer token, no redirects, no proxy environment, bounded files and resource limits, bounded logs, safe artifact filenames and bounded artifact size.
- OAuth callback uses random state and PKCE S256; the API issues a short-lived signed session cookie. Mutating cookie-authenticated API requests require a CSRF header.
- Repository grants define `viewer`, `developer`, `maintainer` and `owner` access. Redis rate limiting fails closed when enabled and Redis is unavailable.
- GitHub webhook HMAC-SHA256 signatures are verified and delivery IDs are deduplicated in PostgreSQL.
- Tasks, approvals keyed by patch hash, audit events, test result/logs, artifact bytes, usage records and optional LangGraph checkpoints can be persisted.
- Optional Langfuse callbacks, token counts, configured-price cost estimates and aggregate success metrics are exposed.

## Required deployment controls

- **Remote sandbox is a protocol client only.** The VM/microVM service is external and not provisioned by this repository. It must enforce isolation outside the guest, egress denial, immutable base images, per-job disk/CPU/memory/PID/time/output limits, no host mounts or credentials, secure cleanup, tenant isolation and adversarial escape tests. See [remote sandbox contract](remote-sandbox-contract.md).
- Do not enable local Docker socket mode on a public or multi-tenant service.
- Enable HTTPS, Secure cookies, strong JWT secrets, restricted CORS, managed secret storage and a stable OAuth callback before turning on authentication.
- Provision repository grants deliberately. Existing repositories created before auth is enabled do not automatically acquire an owner grant; seed grants through a trusted operator process.
- Configure GitHub App repository permissions and event subscriptions narrowly. Installation tokens are scoped to an individual repository by the application.
- A GitHub 403 when reading classic branch protection is reported as `unknown`; a 404 is `not_detected` for that endpoint, not proof that repository rulesets are absent. The App should not request broad administration permission solely to read protection settings.
- Set model-specific token prices to make cost estimates meaningful. Metrics are estimates; there is no per-task spend enforcement yet.
- Test logs are stored in PostgreSQL task/test records and artifacts in PostgreSQL blob records. Use encrypted private object storage for larger/high-volume artifacts and define retention.
- PostgreSQL checkpoint content may contain code and task context. Protect database credentials, backups and storage encryption; add encrypted checkpoint serialization where policy requires it.
- Coding generation can run through a PostgreSQL-backed Celery queue when `TASK_QUEUE_ENABLED=true`. Redis is only the wake-up transport; job identity, attempts and leases are stored in PostgreSQL. Delivery is at-least-once, so verify duplicate delivery, worker crash, stale-lease recovery, queue load and database restore before production. Repository indexing still uses FastAPI `BackgroundTasks`.

## Not yet certified

- No production VM/microVM executor is shipped or deployed here.
- No live OAuth/GitHub App installation, actual webhook delivery, external runner, database restore, or model-backed end-to-end run has been performed as part of this code change.
- No independent penetration test, guest escape test, egress verification, or multi-tenant isolation certification has been performed.
- With `REVIEWER_ENABLED=true`, the review node uses a separately configured HTTPS endpoint, model and API key; it does not silently fall back to the generation model. When disabled, the legacy same-model second call remains available for local compatibility.
- Reviewer model/provider calibration and a labeled reviewer benchmark remain pending.
