# ADR 0007: multi-language indexing and repository symbol graph

- **Status:** Accepted
- **Date:** 2026-12-08
- **Context:** The original indexer only accepted Python source. Repositories containing Java, JavaScript, TypeScript or Ruby code therefore had incomplete retrieval context. The existing chunk metadata had path/symbol/line information but no persisted cross-file references. Repository indexing also ran in FastAPI BackgroundTasks, despite the new durable worker queue.
- **Decision:** Add Tree-sitter grammars and syntax-aware chunks for Java, JavaScript, TypeScript/TSX and Ruby; persist syntax-derived code symbols and import/call relationships; add graph expansion after dense/lexical RRF; move repository indexing to the PostgreSQL/Celery job ledger when queue mode is enabled.
- **Rationale:** Tree-sitter provides language-aware syntax without executing repository content. A repository-scoped symbol graph can improve context selection when a top-ranked function depends on another file. The existing durable queue can manage indexing and coding generation consistently.
- **Resolution policy:** Import paths are matched against repository-relative paths, including suffix matches for common source-root layouts. Call targets resolve only when a symbol name has one unique match. Ambiguous and unresolved references remain as named edges without a target symbol ID.
- **Consequences:**
  - Indexing is multi-language, but patch generation and sandbox testing remain Python-only until language-specific validators and approved test profiles are delivered.
  - Symbol and edge records are rebuilt for the indexed repository snapshot on every index job; embeddings and unchanged chunks remain incremental.
  - Graph expansion is a bounded, lower-ranked retrieval supplement and must never bypass repository authorization or pinned-source checks.
  - Retrieval benchmarks and labeled evaluation fixtures are still required before asserting quality improvements.
