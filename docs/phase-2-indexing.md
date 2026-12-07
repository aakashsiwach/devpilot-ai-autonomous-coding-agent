# Phase 2 — Repository indexing and code retrieval

## Scope shipped
Phase 2 adds read-only source ingestion and repository-level retrieval:
- Accept only HTTPS GitHub.com repository URLs (owner/repository path).
- Read commit metadata, recursive Git tree and blobs through GitHub REST API.
- Refuse truncated trees rather than storing a partial snapshot as complete.
- Index Python source files only in this iteration.
- Exclude common generated/vendor directories, secrets and unsafe paths.
- Enforce configurable maximum file count and file size.
- Parse symbols with Tree-sitter, preserve path/symbol/line metadata, and chunk large symbols.
- Detect unchanged files by SHA-256 checksum; rebuild chunks only for changed files.
- Remove stale indexed files after a complete tree scan.
- Create embeddings in batches and store 1536-dimensional vectors in pgvector.
- Search with dense vector similarity + PostgreSQL full-text matching, fuse ranks with RRF, and use a small lexical-overlap reranker.

## Configuration
Set these values in `.env`:
- `OPENAI_API_KEY`: required when changed Python chunks need embeddings.
- `OPENAI_EMBEDDING_MODEL=text-embedding-3-small`: outputs 1536 dimensions by default.
- `GITHUB_TOKEN`: optional for public repositories; recommended for rate limits and needed for private repositories. Use a fine-grained token with read-only repository contents permission for local development.
- `INDEX_MAX_FILES=500`
- `INDEX_MAX_FILE_BYTES=250000`

Use a short-lived GitHub App installation token in production. Do not use a broad personal access token in a deployed service.

## Run locally
1. Copy `.env.example` to `.env`, set database, OpenAI and (as appropriate) GitHub credentials.
2. Run `docker compose up --build -d`.
3. Confirm `GET /api/v1/health`.
4. Register a repository:
   ```http
   POST /api/v1/repositories
   Content-Type: application/json

   {"name":"my-project","clone_url":"https://github.com/owner/repository","default_branch":"main"}
   ```
5. Start indexing:
   ```http
   POST /api/v1/repositories/{repository_id}/index
   ```
6. Poll `GET /api/v1/repositories/{repository_id}/index` until status is `indexed` or `failed`.
7. Search:
   ```http
   POST /api/v1/repositories/{repository_id}/search
   Content-Type: application/json

   {"query":"JWT expiry validation middleware","limit":8}
   ```

The interactive API specification is at `http://localhost:8000/docs`.

## Database initialization / upgrade
On a fresh Docker volume, `backend/sql/schema.sql` is mounted into the Postgres initialization directory. If Postgres was initialized before the Phase 2 schema update, apply the idempotent schema manually:

```bash
docker compose exec -T postgres psql -U devpilot -d devpilot < backend/sql/schema.sql
```

The schema adds the index status/count/error fields and FTS index if they do not already exist.

## Incremental behavior
Each completed index stores the source commit SHA. Each candidate file is hashed using SHA-256:
- same path + same checksum: retain existing chunks and embeddings;
- same path + changed checksum: replace that file's chunks;
- removed or no-longer-eligible path: delete stale file/chunk rows;
- truncated Git tree: fail the run and preserve the previous completed snapshot.

An index run is transactional after the indexing status is recorded. Failed embedding or database writes roll back the new file/chunk snapshot and mark the run failed.

## Security boundary
The GitHub integration reads JSON REST resources from a fixed `api.github.com` base URL. It does not follow redirects or invoke git/shell commands. Repository text is treated as untrusted data and is parsed, never executed. Path validation plus a temporary workspace prevent repository paths from escaping the indexing directory. File allowlisting is deliberately conservative and currently supports Python only.

The indexing API currently uses FastAPI's in-process background task mechanism and the API's repository registry remains in-memory. Move indexing jobs to Celery and persist repository ownership/authorization before public multi-user deployment. Private repository token handling and organization/repository authorization need a GitHub App integration for production.

## Known limitations
- Python source only; Java, JS/TS, Ruby, Swift and Kotlin parsers are not yet enabled.
- Tree-sitter chunking is syntax-aware but nested symbols can produce overlapping chunks.
- No import/call graph or cross-file symbol graph yet.
- RRF + lexical overlap is a baseline reranker, not a learned cross-encoder.
- Embedding dimension is fixed at 1536 in the schema; changing model dimensions needs a migration.
- The dashboard now exposes repository registration, index status, indexing trigger and code search controls.
