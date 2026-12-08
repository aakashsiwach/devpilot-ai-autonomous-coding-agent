-- Additive Phase 6 schema for durable Celery execution jobs.
-- PostgreSQL is the source of truth; Redis messages only wake workers.
CREATE TABLE IF NOT EXISTS execution_job_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  job_type VARCHAR(40) NOT NULL,
  idempotency_key VARCHAR(160) NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'queued',
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  dispatched_at TIMESTAMPTZ,
  locked_at TIMESTAMPTZ,
  locked_by VARCHAR(160),
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  CONSTRAINT uq_execution_job_idempotency UNIQUE(job_type, idempotency_key),
  CONSTRAINT ck_execution_job_status CHECK(status IN ('queued', 'running', 'completed', 'failed')),
  CONSTRAINT ck_execution_job_attempts CHECK(attempts >= 0 AND max_attempts > 0)
);
CREATE INDEX IF NOT EXISTS ix_execution_job_dispatch
  ON execution_job_records(status, available_at, dispatched_at);
CREATE INDEX IF NOT EXISTS ix_execution_job_task
  ON execution_job_records(task_id, created_at DESC);
