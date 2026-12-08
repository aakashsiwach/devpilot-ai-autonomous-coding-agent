"""Create additive Phase 5 tables. Existing tables and data are never dropped."""
from app.db import get_engine
from app.db_models import Base


def initialize_database() -> None:
    Base.metadata.create_all(bind=get_engine())


if __name__ == "__main__":
    initialize_database()
    print("DevPilot database schema is up to date.")
