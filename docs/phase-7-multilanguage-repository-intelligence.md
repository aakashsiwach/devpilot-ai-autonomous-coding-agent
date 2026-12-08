# Phase 7 — Multi-language repository intelligence

Phase 7 expands repository understanding beyond Python and moves repository indexing onto the durable job queue. It does not yet make non-Python files writable patch targets.

## Supported source languages

The indexer recognizes these source extensions and Tree-sitter grammars:

| Language | Extensions |
|---|---|
| Python | .py |
| Java | .java |
| JavaScript | .js, .jsx, .mjs, .cjs |
| TypeScript | .ts, .tsx |
| Ruby | .rb |

All existing path, size, generated-folder, vendor-folder and sensitive-file restrictions still apply. Parsing does not execute repository code. Each file's language is stored on its code_files record and chunk metadata.

## Symbol graph

The indexer stores syntax-derived definitions in code_symbols and references in code_relationships.

- Definitions include classes, interfaces, enums, records, functions, methods, constructors, modules and type aliases where the language grammar exposes them.
- References include imports and call sites.
- Import paths are resolved against repository file paths where possible.
- Calls are resolved only when the referenced symbol name has one unambiguous repository-local match.
- Unresolved references are retained as named edges with source path, line and relation type instead of being discarded.
- Symbol graph records are rebuilt from the pinned repository snapshot on each index pass. Embeddings and unchanged code chunks remain incremental.

The graph is advisory. It does not grant access to another repository, authorize a file modification or replace commit-pinned source verification.

## Retrieval and API

Hybrid dense/lexical retrieval still performs RRF and lexical-overlap reranking first. It then expands a small number of results through resolved outgoing graph relationships, adding directly related source chunks as lower-priority context.

Inspect a repository graph with:

GET /api/v1/repositories/{id}/graph?limit=200

The response contains deduplicated symbol nodes and relationship edges, including unresolved references.

## Durable indexing jobs

When TASK_QUEUE_ENABLED=true, repository indexing uses the same PostgreSQL execution-job ledger as coding tasks:

1. The API marks the repository queued and inserts a repository_index job.
2. Celery Beat dispatches the durable job ID.
3. A worker claims the lease, marks the repository indexing, and runs the read-only indexer.
4. The worker persists index status, commit SHA, file/chunk counts and the job result.
5. API status reads refresh repository state from PostgreSQL.

Use GET /api/v1/repositories/{id}/index/job for the job ledger details. The prior FastAPI BackgroundTasks path remains available only when TASK_QUEUE_ENABLED=false.

## Database migration

- backend/sql/phase7.sql creates the symbol and relationship tables and upgrades the Phase 6 job ledger to support repository-index jobs.
- AUTO_MIGRATE=true also performs the additive execution-job column/constraint upgrade at startup after SQLAlchemy creates missing tables.
- For existing volumes, apply the additive migration or run the application's migration command; Docker init scripts run only for a new database volume.

## Explicit remaining boundary

Code generation and patch validation still accept Python paths only. Java, JavaScript, TypeScript and Ruby chunks can inform retrieval and planning, but DevPilot will not produce executable cross-language patches until language-specific patch validation and approved sandbox test profiles are implemented. Retrieval evaluation fixtures and numeric baseline reports also remain pending.
