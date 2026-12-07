"""Application service used by FastAPI background indexing tasks."""
from app.db import get_session
from app.rag.indexer import RepositoryIndexer


def run_repository_index(repository_id: str, clone_url: str, branch: str) -> dict:
    session = get_session()
    try:
        indexer = RepositoryIndexer(session)
        return indexer.index(repository_id, clone_url, branch)
    finally:
        session.close()
