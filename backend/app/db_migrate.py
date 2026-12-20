"""Additive SQLAlchemy schema creation and compatibility migrations."""
from sqlalchemy import inspect, text

from app.db import get_engine
from app.db_models import Base


def initialize_database() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    # Phase 7 upgrades databases created by the earlier Phase 6 schema, where
    # execution_job_records.task_id was NOT NULL and repository jobs were unsupported.
    with engine.begin() as connection:
        inspector = inspect(connection)
        if "execution_job_records" in inspector.get_table_names():
            columns = {
                column["name"]: column
                for column in inspector.get_columns("execution_job_records")
            }
            if "repository_id" not in columns:
                connection.execute(text(
                    "ALTER TABLE execution_job_records "
                    "ADD COLUMN repository_id UUID REFERENCES repositories(id) ON DELETE CASCADE"
                ))
            task_column = columns.get("task_id")
            if task_column is not None and not task_column.get("nullable", True):
                connection.execute(text(
                    "ALTER TABLE execution_job_records ALTER COLUMN task_id DROP NOT NULL"
                ))
            connection.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_execution_job_records_repository_id
                ON execution_job_records(repository_id)
            """))
            connection.execute(text("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_constraint
                        WHERE conname = 'ck_execution_job_entity'
                    ) THEN
                        ALTER TABLE execution_job_records
                        ADD CONSTRAINT ck_execution_job_entity CHECK (
                            (job_type = 'coding_task' AND task_id IS NOT NULL AND repository_id IS NULL)
                            OR
                            (job_type = 'repository_index' AND task_id IS NULL AND repository_id IS NOT NULL)
                        );
                    END IF;
                END $$;
            """))


if __name__ == "__main__":
    initialize_database()
    print("DevPilot database schema is up to date.")
