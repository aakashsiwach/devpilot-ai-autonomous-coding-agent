# Phase 3 — Source-grounded patch proposal workflow

## Flow
1. A coding task must reference a registered and successfully indexed repository.
2. DevPilot performs hybrid retrieval (dense vectors + full-text search + RRF).
3. It reads the complete current source for up to four high-ranking Python files.
4. It compares the current GitHub HEAD with the index commit SHA and refuses stale indexes.
5. LangGraph requests a structured plan from the configured chat model.
6. The coding agent returns complete updated contents for up to three retrieved files, each no larger than 18 KB in this workflow.
7. The server creates a unified diff from the original and proposed content.
8. Validation checks exact retrieved-path membership, Python-only targets, no additions/deletions/renames, AST syntax, file count and patch/file size.
9. A second structured LLM call reviews the patch. Revisions are limited to two attempts.
10. A patch accepted by the AI reviewer moves to `waiting_approval`; a human can inspect and approve or reject it in the dashboard.

## Configuration
- `OPENAI_API_KEY` is required for chat and embeddings.
- `OPENAI_MODEL` selects the chat model (default `gpt-4.1-mini`).
- `OPENAI_EMBEDDING_MODEL` must match the 1536-dimensional pgvector schema (default `text-embedding-3-small`).
- `GITHUB_TOKEN` is used for private repository read access and GitHub API rate limits.

## Try it
1. Start the services and register a GitHub repository.
2. Index the repository and wait for `index_status=indexed`.
3. Create a task in the dashboard.
4. Click **Run coding agent**.
5. Inspect the plan, retrieved paths, AI review findings and unified diff.
6. Approve or reject the proposal.

API endpoints:
- `POST /api/v1/tasks`
- `POST /api/v1/tasks/{id}/run`
- `GET /api/v1/tasks/{id}/diff`
- `POST /api/v1/tasks/{id}/approve`
- `POST /api/v1/tasks/{id}/reject`

## Current constraints
- Python-only source files.
- Up to four context source files, each complete and no larger than 18 KB.
- Up to three files changed per patch.
- At most two model revision attempts.
- Task must run against the indexed default branch and exact indexed commit.
- Human approval is required before any future patch-application feature.

## Explicitly not included yet
Human approval only records approval state. It does not write files. Tests are not executed, repository code is never run, and no GitHub branch/commit/PR is created. Durable task/checkpoint state, authentication and RBAC remain outstanding.
