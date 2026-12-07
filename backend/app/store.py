"""Development-only in-memory store. Replace with SQLAlchemy repositories for production."""
from app.models import Repository, Task

repositories: dict[str, Repository] = {}
tasks: dict[str, Task] = {}
