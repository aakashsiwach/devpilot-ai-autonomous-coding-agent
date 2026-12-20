"""Repository-scoped hybrid retrieval with Reciprocal Rank Fusion and lightweight reranking."""
from dataclasses import dataclass
import re
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session


@dataclass
class RetrievedChunk:
    path: str
    symbol: str
    content: str
    start_line: int
    end_line: int
    score: float
    retrieval_methods: list[str]
    language: str = ""


def reciprocal_rank_fusion(
    rankings: list[list[dict]], rank_constant: int = 60
) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            key = str(item["id"])
            scores[key] = scores.get(key, 0.0) + 1.0 / (rank_constant + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


def _lexical_overlap(query: str, content: str) -> float:
    query_terms = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{1,}", query.lower()))
    content_terms = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{1,}", content.lower()))
    if not query_terms:
        return 0.0
    return len(query_terms & content_terms) / len(query_terms)


class RepositoryRetriever:
    def __init__(self, session: Session) -> None:
        self.session = session

    def search(
        self,
        repository_id: str,
        query: str,
        query_embedding: list[float],
        limit: int = 8,
        candidate_limit: int = 40,
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        repository_uuid = UUID(repository_id)
        if len(query_embedding) != 1536:
            raise ValueError("Query embedding dimension must be 1536")
        dense_rows = self.session.execute(
            text("""
                SELECT cc.id::text AS id, cf.path, cf.language, cc.symbol, cc.content,
                       cc.start_line, cc.end_line
                FROM code_chunks cc
                JOIN code_files cf ON cf.id = cc.file_id
                WHERE cf.repository_id = :repository_id AND cc.embedding IS NOT NULL
                ORDER BY cc.embedding <=> CAST(:embedding AS vector)
                LIMIT :candidate_limit
            """),
            {
                "repository_id": repository_uuid,
                "embedding": "[" + ",".join(str(value) for value in query_embedding) + "]",
                "candidate_limit": candidate_limit,
            },
        ).mappings().all()
        lexical_rows = self.session.execute(
            text("""
                SELECT cc.id::text AS id, cf.path, cc.symbol, cc.content,
                       cc.start_line, cc.end_line
                FROM code_chunks cc
                JOIN code_files cf ON cf.id = cc.file_id
                WHERE cf.repository_id = :repository_id
                  AND to_tsvector('english', coalesce(cc.content, ''))
                      @@ websearch_to_tsquery('english', :query)
                ORDER BY ts_rank_cd(
                    to_tsvector('english', coalesce(cc.content, '')),
                    websearch_to_tsquery('english', :query)
                ) DESC
                LIMIT :candidate_limit
            """),
            {"repository_id": repository_uuid, "query": query, "candidate_limit": candidate_limit},
        ).mappings().all()

        combined: dict[str, dict] = {}
        for method, rows in (("dense", dense_rows), ("lexical", lexical_rows)):
            for row in rows:
                item = dict(row)
                key = str(item["id"])
                current = combined.setdefault(key, {**item, "methods": []})
                current["methods"].append(method)

        fused = reciprocal_rank_fusion(
            [[dict(row) for row in dense_rows], [dict(row) for row in lexical_rows]]
        )
        reranked = []
        for chunk_id, rrf_score in fused:
            item = combined[chunk_id]
            overlap = _lexical_overlap(query, item["content"] + " " + (item["symbol"] or ""))
            # RRF provides rank fusion; overlap breaks ties in favor of code containing query terms.
            reranked.append((chunk_id, rrf_score + (0.15 * overlap)))
        reranked.sort(key=lambda pair: pair[1], reverse=True)

        results = []
        for chunk_id, score in reranked[:limit]:
            item = combined[chunk_id]
            results.append(RetrievedChunk(
                path=item["path"],
                symbol=item["symbol"] or "",
                content=item["content"],
                start_line=item["start_line"] or 1,
                end_line=item["end_line"] or 1,
                score=score,
                retrieval_methods=item["methods"],
                language=str(item.get("language") or ""),
            ))
        # Expand a small number of high-confidence cross-file links. Graph edges are
        # advisory retrieval signals; the original dense/lexical ranking remains first.
        seed_paths = list(dict.fromkeys(item.path for item in results[: min(6, len(results))]))
        if seed_paths:
            related_rows = self.session.execute(
                text("""
                    SELECT DISTINCT target_file.path AS path, target_file.language AS language,
                           target_symbol.name AS symbol,
                           relationship.relation_type
                    FROM code_relationships relationship
                    JOIN code_symbols source_symbol
                      ON source_symbol.id = relationship.source_symbol_id
                    JOIN code_files source_file
                      ON source_file.id = source_symbol.file_id
                    JOIN code_symbols target_symbol
                      ON target_symbol.id = relationship.target_symbol_id
                    JOIN code_files target_file
                      ON target_file.id = target_symbol.file_id
                    WHERE relationship.repository_id = :repository_id
                      AND source_file.path IN :seed_paths
                      AND target_file.repository_id = :repository_id
                      AND source_file.path <> target_file.path
                    ORDER BY relationship.relation_type, target_file.path, target_symbol.name
                    LIMIT :graph_limit
                """).bindparams(bindparam("seed_paths", expanding=True)),
                {
                    "repository_id": repository_uuid,
                    "seed_paths": seed_paths,
                    "graph_limit": min(12, max(2, limit)),
                },
            ).mappings().all()

            existing_keys = {(item.path, item.symbol) for item in results}
            graph_added = 0
            for related in related_rows:
                related_path = str(related["path"])
                related_symbol = str(related["symbol"])
                related_chunks = self.session.execute(
                    text("""
                        SELECT cf.path, cf.language, cc.symbol, cc.content, cc.start_line, cc.end_line
                        FROM code_chunks cc
                        JOIN code_files cf ON cf.id = cc.file_id
                        WHERE cf.repository_id = :repository_id
                          AND cf.path = :path
                          AND (
                            cc.symbol = :symbol
                            OR cc.symbol LIKE :symbol_part_pattern
                            OR cc.chunk_type = 'module'
                          )
                        ORDER BY
                          CASE WHEN cc.symbol = :symbol THEN 0
                               WHEN cc.chunk_type = 'module' THEN 2 ELSE 1 END,
                          cc.start_line
                        LIMIT 2
                    """),
                    {
                        "repository_id": repository_uuid,
                        "path": related_path,
                        "symbol": related_symbol,
                        "symbol_part_pattern": related_symbol + "#part%",
                    },
                ).mappings().all()
                for row in related_chunks:
                    key = (str(row["path"]), str(row["symbol"] or ""))
                    if key in existing_keys:
                        continue
                    results.append(RetrievedChunk(
                        path=str(row["path"]),
                        symbol=str(row["symbol"] or ""),
                        content=str(row["content"]),
                        start_line=int(row["start_line"] or 1),
                        end_line=int(row["end_line"] or 1),
                        score=0.0001,
                        retrieval_methods=["graph"],
                        language=str(row["language"] or ""),
                    ))
                    existing_keys.add(key)
                    graph_added += 1
                    if graph_added >= min(3, max(1, limit // 4)):
                        break
                if graph_added >= min(3, max(1, limit // 4)):
                    break

        return results
