"""Embedding-backed repository search service."""
from app.db import get_session
from app.rag.embeddings import EmbeddingService
from app.rag.retriever import RepositoryRetriever


def search_repository(repository_id: str, query: str, limit: int = 8, candidate_limit: int = 40) -> list[dict]:
    embedder = EmbeddingService()
    query_vector = embedder.embed_query(query)
    if len(query_vector) != 1536:
        raise ValueError("Embedding model output must have 1536 dimensions")
    session = get_session()
    try:
        chunks = RepositoryRetriever(session).search(
            repository_id=repository_id,
            query=query,
            query_embedding=query_vector,
            limit=limit,
            candidate_limit=candidate_limit,
        )
        return [
            {
                "path": item.path,
                "language": item.language,
                "symbol": item.symbol,
                "content": item.content,
                "start_line": item.start_line,
                "end_line": item.end_line,
                "score": item.score,
                "retrieval_methods": item.retrieval_methods,
            }
            for item in chunks
        ]
    finally:
        session.close()
