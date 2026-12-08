# Phase 6 — Durable coding-task worker queue

This phase moves coding-task generation out of the FastAPI request process when
`TASK_QUEUE_ENABLED=true`. It does not change the approval, test, or draft-PR gates.

## Components

- **PostgreSQL execution ledger:** stores each job, stable idempotency key, status, payload, attempt count, availability time, dispatch reservation, worker lease and last error.
- **Redis/Celery:** transports wake-up messages. Losing a Celery message does not delete the PostgreSQL job.
- **Celery Beat dispatcher:** periodically discovers queued jobs and jobs with expired worker leases. It reserves rows transactionally before publishing messages; an unpublished reservation becomes eligible again after `WORKER_DISPATCH_RETRY_SECONDS`.
- **Coding worker:** atomically claims a job using a conditional PostgreSQL update. A duplicate message that cannot claim the row exits without running LangGraph.
- **API task-state refresh:** reads refresh their task snapshot from PostgreSQL, including while an SSE connection is open, so API replicas observe worker updates.

## Request flow

1. The API validates the task and the indexed repository commit.
2. It persists the task snapshot, then inserts a job using the unique key
   `coding-task:{task_id}:generation:v1`.
3. The endpoint returns HTTP 202 and a `job_id`; it does not invoke the coding graph.
4. Beat publishes the job ID to Celery. Workers acquire the lease and persist `running`.
5. The worker runs retrieval, planning, patch generation, validation and AI review.
6. The worker persists either `waiting_approval` or `failed` and completes the job.
7. A human still approves the exact patch before test execution. Test execution and PR publishing remain separate explicit API actions.

The job status is available at `GET /api/v1/tasks/{task_id}/job`.

## Reliability semantics

- Job creation is idempotent for a task generation request.
- Worker claim is an atomic compare-and-set against the job status and lease expiry.
- Celery delivery is **at-least-once**, not exactly-once. Duplicate or stale messages cannot run concurrently while a valid lease exists.
- Transient worker exceptions release the lease and schedule bounded exponential backoff.
- The dispatcher retries wake-up publication when a dispatch reservation becomes stale.
- A worker lease expires after `WORKER_JOB_LEASE_SECONDS`. The worker hard time limit is shorter than the default lease, allowing a crashed process to be reclaimed safely.
- When the last lease expires after the attempt limit, the dispatcher marks the job and still-running task failed.
- If a worker crashes after persisting the final task state but before completing the job, the next worker sees the task is already past generation and completes the job without generating another patch.

A crash during model generation can result in another model invocation after lease expiry. This can incur duplicate provider cost; exactly-once LLM calls cannot be guaranteed across process crashes.

## Configuration

The example `.env.example` enables the queue alongside PostgreSQL persistence:

- `TASK_QUEUE_ENABLED=true`
- `PERSISTENCE_ENABLED=true`
- `WORKER_JOB_LEASE_SECONDS=1200`
- `WORKER_JOB_MAX_ATTEMPTS=3`
- `WORKER_DISPATCH_INTERVAL_SECONDS=10`
- `WORKER_DISPATCH_RETRY_SECONDS=30`

Run at least one worker and exactly one active Beat scheduler per deployment. For production, run Beat as a separately managed singleton; the Compose scheduler service is for local development. Scale Celery workers horizontally only after setting database pool limits and validating model-provider concurrency/rate limits.

## Migration

- `AUTO_MIGRATE=true` creates the new SQLAlchemy table on startup.
- `backend/sql/phase6.sql` is also mounted as the third Postgres init script for new local volumes.
- Existing volumes do not rerun Docker init scripts; use `AUTO_MIGRATE=true` or apply the additive SQL manually.

## Remaining production validation

The code includes unit tests for duplicate delivery rejection, retry behavior, API asynchronous acceptance and the human-approval transition. It does not claim a deployed crash/recovery or throughput test. Before production, verify Redis outage/recovery, process termination mid-generation, lease expiry, concurrent Beat dispatchers, PostgreSQL failover/restore, queue backpressure, metrics/alerts, and tenant-level queue quotas.

Repository indexing still uses FastAPI `BackgroundTasks`; it is a separate pending migration and is intentionally not represented as completed by this phase.
