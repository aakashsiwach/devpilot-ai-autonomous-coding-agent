"""Embedding adapter. Requires OPENAI_API_KEY at runtime."""
from app.core.config import settings


class EmbeddingService:
    def __init__(self) -> None:
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        try:
            from langchain_openai import OpenAIEmbeddings
        except ImportError as exc:
            raise RuntimeError("Install the langchain-openai dependency") from exc
        self._client = OpenAIEmbeddings(
            model=settings.openai_embedding_model,
            api_key=settings.openai_api_key,
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._client.embed_documents(texts)
        if any(not vector for vector in vectors):
            raise ValueError("Embedding provider returned an empty vector")
        dimensions = {len(vector) for vector in vectors}
        if len(dimensions) != 1:
            raise ValueError("Embedding provider returned inconsistent vector dimensions")
        return vectors

    def embed_query(self, query: str) -> list[float]:
        if not query.strip():
            raise ValueError("Query cannot be empty")
        return self._client.embed_query(query)
