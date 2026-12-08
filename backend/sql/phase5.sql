-- Additive Phase 5 schema. Safe to run against a Phase 4 database.
CREATE TABLE IF NOT EXISTS task_state_records (
  id UUID PRIMARY KEY,
  repository_id VARCHAR(64) NOT NULL,
  owner_id VARCHAR(128),
  status VARCHAR(32) NOT NULL,
  state JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_task_state_records_repository_id ON task_state_records(repository_id);
CREATE INDEX IF NOT EXISTS ix_task_state_records_owner_id ON task_state_records(owner_id);
CREATE INDEX IF NOT EXISTS ix_task_state_records_status ON task_state_records(status);

CREATE TABLE IF NOT EXISTS task_approval_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  patch_sha256 VARCHAR(64) NOT NULL,
  approved_by VARCHAR(128),
  comment TEXT,
  approved_at TIMESTAMPTZ NOT NULL,
  CONSTRAINT uq_task_approval_patch_version UNIQUE(task_id, patch_sha256, approved_at)
);

CREATE TABLE IF NOT EXISTS task_audit_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  actor_id VARCHAR(128),
  event JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_task_audit_sequence UNIQUE(task_id, sequence)
);

CREATE TABLE IF NOT EXISTS task_test_run_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  result_sha256 VARCHAR(64) NOT NULL,
  result JSONB NOT NULL,
  artifact_uri TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_task_test_result UNIQUE(task_id, result_sha256)
);

CREATE TABLE IF NOT EXISTS repository_grants (
  repository_id VARCHAR(64) NOT NULL,
  principal_id VARCHAR(128) NOT NULL,
  role VARCHAR(24) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY(repository_id, principal_id),
  CONSTRAINT ck_repository_grant_role CHECK(role IN ('viewer', 'developer', 'maintainer', 'owner'))
);

CREATE TABLE IF NOT EXISTS github_webhook_deliveries (
  delivery_id VARCHAR(128) PRIMARY KEY,
  event_name VARCHAR(64) NOT NULL,
  payload_sha256 VARCHAR(64) NOT NULL,
  payload JSONB NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_usage_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  model VARCHAR(128) NOT NULL,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  estimated_cost_usd NUMERIC(14,8) NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);


CREATE TABLE IF NOT EXISTS task_artifact_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES task_state_records(id) ON DELETE CASCADE,
  filename VARCHAR(255) NOT NULL,
  media_type VARCHAR(128) NOT NULL,
  sha256 VARCHAR(64) NOT NULL,
  content_base64 TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_task_artifact_hash UNIQUE(task_id, sha256)
);
