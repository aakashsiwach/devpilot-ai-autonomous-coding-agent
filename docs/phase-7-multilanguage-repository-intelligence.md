# Phase 7 — Multi-language repository intelligence and coding

Phase 7 expands repository understanding beyond Python, moves repository indexing onto the durable job queue, and makes supported languages eligible for source-grounded patch generation.

## Supported source languages

| Language | Extensions |
|---|---|
| Python | .py |
| Java | .java |
| JavaScript | .js, .jsx, .mjs, .cjs |
| TypeScript | .ts, .tsx |
| Ruby | .rb |

All existing path, size, generated-folder, vendor-folder and sensitive-file restrictions still apply. Parsing does not execute repository code. Each file's language is stored on its code_files record and chunk metadata.

## Symbol graph

The indexer stores syntax-derived definitions in code_symbols and references in code_relationships. Definitions include classes, interfaces, enums, records, functions, methods, constructors, modules and type aliases where the grammar exposes them. References include imports and call sites. Unambiguous repository-local imports and calls are linked; unresolved references are retained with source path, line and relation type.

Symbol graph records are rebuilt from the pinned repository snapshot on each index pass. Embeddings and unchanged code chunks remain incremental. The graph is advisory and never grants cross-repository access or patch authorization.

## Retrieval and API

Hybrid dense/lexical retrieval runs RRF and lexical-overlap reranking first. It then expands a small number of results through resolved outgoing graph relationships, adding directly related source chunks as lower-priority context.

Inspect a repository graph with:

`GET /api/v1/repositories/{id}/graph?limit=200`

## Durable indexing jobs

When `TASK_QUEUE_ENABLED=true`, repository indexing uses the same PostgreSQL execution-job ledger as coding tasks. The API persists the queued state and job; Celery Beat dispatches its ID; the worker claims an atomic lease and runs the read-only indexer; it persists status, commit SHA and counts. API reads refresh repository state from PostgreSQL. Use `GET /api/v1/repositories/{id}/index/job` for job details.

## Multi-language coding and validation

The coding context loader chooses complete, retrieved source files in the indexed language set and verifies that the live branch still matches the indexed commit. The patch validator:

- Accepts only Python, Java, JavaScript, TypeScript/TSX and Ruby source paths.
- Uses Python AST for Python and Tree-sitter error/missing nodes for other languages.
- Rejects path traversal, unsupported files, un-retrieved files, file additions/deletions/renames, oversized files and oversized diffs.
- Reconstructs unified diffs from complete original and proposed file contents.

The execution workspace is re-fetched from the approved commit. It accepts only regular non-executable source files and a narrow manifest/config allowlist, then verifies that the proposed diff exactly matches the approved contents before overlaying the patch.

## Fixed sandbox test profiles

The model cannot provide executable shell commands. DevPilot selects from static profile IDs based on the workspace:

- `python-pytest`
- `node-package-test` or `node-test`
- `typescript-test`
- `java-maven-test`, `java-gradle-test` or a conservative `java-compile` fallback
- `ruby-bundle-test` or `ruby-minitest`

The local Docker sandbox image contains the required language runtimes. The runner uses a fixed argument list with `shell=False`, no network, non-root execution, a read-only root filesystem, dropped capabilities, ephemeral tmpfs and CPU/memory/PID/time/log limits. The remote sandbox adapter sends the selected profile IDs and requires the external executor to enforce the same allowlist.

## Dependency and deployment boundary

The local sandbox does not dynamically install dependencies. Python remote requirements are accepted only with exact versions and SHA-256 hashes. The external executor must provision immutable, trusted offline caches for npm packages, Maven/Gradle artifacts and Ruby gems, verify lockfile/manifest digests, prohibit network dependency resolution and fail closed on missing packages. This repository supplies the API contract, not the external VM/microVM service or its cache provisioning.

Retrieval evaluation fixtures and numeric hit-rate/Recall@k/MRR/nDCG baselines remain pending.
