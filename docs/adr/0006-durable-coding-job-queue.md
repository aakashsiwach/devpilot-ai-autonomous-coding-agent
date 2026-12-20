# ADR 0006: PostgreSQL-backed durable coding-job queue

- **Status:** Accepted
- **Date:** 2026-12-08
- **Context:** The Phase 5 API invoked LangGraph synchronously inside `POST /tasks/{id}/run`. FastAPI process restarts, request timeouts and horizontal API scaling made long-running generation unreliable. A Celery worker and Redis dependency already existed, but there was no durable job record, idempotency contract or worker claim protocol.
- **Decision:** Store coding execution jobs in PostgreSQL and use Celery/Redis only to wake workers. Use one stable task-scoped idempotency key, an atomic PostgreSQL lease for worker claims, bounded retries with backoff, and a periodic Celery Beat dispatcher that republishes queued or lease-expired jobs. The API returns HTTP 202 when this mode is enabled.
- **Rationale:** PostgreSQL is already the task-state system of record. A database ledger avoids treating a transient broker message as the only copy of work. Conditional updates prevent duplicate deliveries from running concurrently. A periodic dispatcher recovers jobs if the API or broker is unavailable at enqueue time.
- **Alternatives considered:**
  - **Synchronous FastAPI execution:** simplest, but request lifetimes and API process availability are coupled to model/provider latency.
  - **Redis/Celery only:** familiar, but broker durability and task acknowledgement alone do not provide an auditable, task-scoped idempotency ledger.
  - **Dedicated message broker/outbox platform:** stronger operational separation, but adds infrastructure before current scale justifies it.
- **Consequences:**
  - PostgreSQL persistence is mandatory when `TASK_QUEUE_ENABLED=true`.
  - A Beat scheduler and one or more workers must be deployed alongside the API.
  - Delivery is at-least-once, not exactly-once. A worker crash during generation may cause another model invocation and duplicate provider cost.
  - Repository indexing remains on FastAPI `BackgroundTasks` for a later migration.
  - Deployment-level outage, load, failover, restore, monitoring and backpressure testing remains required before production use.
- **Safety invariants:** The worker only generates and reviews a proposed patch. It does not approve the patch, run tests, publish a PR or merge changes. Each patch still requires an explicit human approval and the existing isolated test/publish workflow.
