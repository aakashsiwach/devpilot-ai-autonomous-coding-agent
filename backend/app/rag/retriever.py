"""Repository retrieval contract. Persist embeddings in pgvector for production."""
from dataclasses import dataclass


@dataclass
class RetrievedChunk:
    path: str
    symbol: str
    content: str
    score: float


class RepositoryRetriever:
    def search(self, repository_id: str, query: str, limit: int = 8) -> list[RetrievedChunk]:
        if not repository_id.strip() or not query.strip():
            return []
        # TODO: embed query, apply repository ACL filter, combine lexical + vector rankings,
        # rerank, and return source locations. Never retrieve across tenant boundaries.
        return []
