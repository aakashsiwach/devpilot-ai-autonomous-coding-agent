# Delivery plan

## Phase 1 — Foundation
- [x] Repository scaffold, API skeleton and frontend shell
- [x] PostgreSQL schema for repository files, code chunks and embeddings
- [x] LangGraph state graph skeleton
- [x] Tree-sitter parser
- [x] Sandbox and GitHub integration boundaries
- [ ] Persistent SQLAlchemy repositories and migrations for all API entities
- [ ] Authentication, RBAC and repository ownership authorization

## Phase 2 — Repository intelligence
- [x] Secure GitHub REST source reader (HTTPS GitHub.com only; read-only)
- [x] Recursive tree retrieval with truncated-tree protection
- [x] Conservative Python allowlist, secret/generated-folder filters and file-size limits
- [x] Syntax-aware Tree-sitter chunks with symbol and line metadata
- [x] SHA-256 incremental file detection and stale-file removal
- [x] OpenAI embedding adapter with 1536-dimension validation
- [x] PostgreSQL + pgvector persistence and HNSW index
- [x] Repository-scoped dense + full-text retrieval
- [x] Reciprocal Rank Fusion and lexical-overlap reranking
- [x] Index status, structure and search API routes
- [x] Dashboard controls for indexing and code search
- [ ] Move indexing jobs from FastAPI BackgroundTasks to Celery
- [ ] Add Java, JavaScript/TypeScript and Ruby parsers
- [ ] Add import/call graph and cross-file symbol relationships
- [ ] Add labeled retrieval evaluation fixtures and report results

## Phase 3 — Coding workflow
- [x] Commit-pinned retrieval context for coding tasks
- [x] Structured planner and patch schemas
- [x] Complete-file model patch proposals and unified diff generation
- [x] Retrieved-path allowlist, Python syntax, size and changed-file validation
- [x] Separate structured AI review and bounded revision loop
- [x] Human review UI to inspect, approve or reject diffs
- [ ] Persist task/run/checkpoint/approval state in PostgreSQL
- [ ] Add durable LangGraph checkpointer and resumable workflows
- [ ] Improve reviewer independence with configurable second model and evaluation

## Phase 4 — Validation and GitHub
- [x] Apply-time source re-fetch pinned to the approved commit
- [x] Diff provenance reconstruction and validation before apply
- [x] Disposable Docker test container with network disabled
- [x] Non-root runner, read-only base FS, dropped capabilities and no-new-privileges
- [x] CPU/memory/PID/wall-clock limits and ephemeral per-task volume
- [x] Bounded test output and task-level test result tracking
- [x] Explicit API/UI action required to execute an approved patch
- [x] GitHub Git-data branch/commit writer and draft-PR endpoint gated by passing tests
- [x] Separate dashboard controls for test execution and PR publication
- [ ] Regression repair loop using sandbox test results
- [ ] Support project-specific offline dependency bundles and test commands
- [ ] GitHub App installation auth, webhook validation and branch ruleset enforcement
- [ ] Replace local Docker socket mode with a dedicated VM/microVM sandbox service
- [ ] Durable test logs, artifacts, approval audit record and execution history
- [ ] Independent security review and adversarial sandbox testing

## Phase 5 — Production readiness
- [ ] Langfuse traces and feedback
- [ ] Offline benchmark and regression evaluation
- [ ] Metrics, alerting, quotas and cost attribution
- [ ] Load, failure-injection and security tests
- [ ] Managed deployment and recovery procedures

## Definition of done
A demo task starts from a pinned repository commit, produces a valid patch, passes sandboxed tests, requires human approval and creates a draft PR only after that approval. Persist the result in a reproducible evaluation run.
