-- Phase 7 additive migrations: repository symbol graph and generalized execution jobs.
ALTER TABLE execution_job_records
  ALTER COLUMN task_id DROP NOT NULL;
ALTER TABLE execution_job_records
  ADD COLUMN IF NOT EXISTS repository_id UUID REFERENCES repositories(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS ix_execution_job_records_repository_id
  ON execution_job_records(repository_id);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'ck_execution_job_entity'
  ) THEN
    ALTER TABLE execution_job_records
      ADD CONSTRAINT ck_execution_job_entity CHECK (
        (job_type = 'coding_task' AND task_id IS NOT NULL AND repository_id IS NULL)
        OR
        (job_type = 'repository_index' AND task_id IS NULL AND repository_id IS NOT NULL)
      );
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS code_symbols (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  repository_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
  file_id UUID NOT NULL REFERENCES code_files(id) ON DELETE CASCADE,
  name VARCHAR(512) NOT NULL,
  qualified_name TEXT NOT NULL,
  kind VARCHAR(32) NOT NULL,
  start_line INTEGER NOT NULL,
  end_line INTEGER NOT NULL,
  signature TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_code_symbol_file_qualified_name UNIQUE(file_id, qualified_name)
);
CREATE INDEX IF NOT EXISTS ix_code_symbols_repository_id ON code_symbols(repository_id);
CREATE INDEX IF NOT EXISTS ix_code_symbols_file_id ON code_symbols(file_id);
CREATE INDEX IF NOT EXISTS ix_code_symbols_name ON code_symbols(name);

CREATE TABLE IF NOT EXISTS code_relationships (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  repository_id UUID NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
  source_symbol_id UUID NOT NULL REFERENCES code_symbols(id) ON DELETE CASCADE,
  target_symbol_id UUID REFERENCES code_symbols(id) ON DELETE SET NULL,
  relation_type VARCHAR(32) NOT NULL,
  target_name TEXT NOT NULL,
  evidence_line INTEGER NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_code_relationships_repository_id ON code_relationships(repository_id);
CREATE INDEX IF NOT EXISTS ix_code_relationships_source_symbol_id ON code_relationships(source_symbol_id);
CREATE INDEX IF NOT EXISTS ix_code_relationships_target_symbol_id ON code_relationships(target_symbol_id);
