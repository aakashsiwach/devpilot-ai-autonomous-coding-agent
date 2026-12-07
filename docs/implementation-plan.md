# Delivery plan

## Phase 1 — Foundation
- [x] Repository scaffold, API skeleton and frontend shell
- [x] PostgreSQL schema for projects, repositories, code chunks, tasks and runs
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
- [ ] Move indexing jobs from in-process FastAPI BackgroundTasks to Celery
- [ ] Add Java, JavaScript/TypeScript and Ruby parsers
- [ ] Add import/call graph and cross-file symbol relationships
- [ ] Add retrieval evaluation corpus with labeled expected files and report metrics

## Phase 3 — Coding workflow
- [ ] Structured task plan and tool schemas grounded in retrieved source
- [ ] Model-backed patch generation with strict output schema
- [ ] Diff parsing, path validation and patch application
- [ ] Independent code review and policy checks
- [ ] LangGraph checkpoint persistence and bounded retries
- [ ] Human approval UI and immutable approval record

## Phase 4 — Validation and GitHub
- [ ] Ephemeral sandbox provider with egress disabled
- [ ] Test execution, logs, timeout/resource limits and artifacts
- [ ] Regression repair loop with max-attempt/token budgets
- [ ] GitHub App installation auth and webhook validation
- [ ] Branch/commit/PR adapter guarded by approval

## Phase 5 — Production readiness
- [ ] Langfuse traces and feedback
- [ ] Offline benchmark and regression evaluation
- [ ] Metrics, alerting, quotas and cost attribution
- [ ] Load, failure-injection and security tests
- [ ] Managed deployment and recovery procedures

## Definition of done
A demo task starts from a pinned repository commit, cites relevant source files, produces a valid patch, passes sandboxed tests, requires human approval, and creates a PR only after approval. Record the outcome in a reproducible evaluation run.
