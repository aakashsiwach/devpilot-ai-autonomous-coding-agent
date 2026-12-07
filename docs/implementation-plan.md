# Delivery plan

## Phase 1 — Foundation
- [x] Repository scaffold, API skeleton and frontend shell
- [x] PostgreSQL schema for projects, repositories, code chunks, tasks and runs
- [x] LangGraph state graph skeleton
- [x] Tree-sitter parser
- [x] Sandbox and GitHub integration boundaries
- [ ] Persistent SQLAlchemy repositories and migrations
- [ ] Authentication, RBAC and repository authorization

## Phase 2 — Repository intelligence
- [ ] Secure repository fetch/clone to isolated workspace
- [ ] Ignore secrets, generated files, vendored folders and oversized files
- [ ] Incremental indexing by commit SHA and file checksum
- [ ] Embedding generation with model/dimension validation
- [ ] Hybrid lexical/vector retrieval and reranking
- [ ] Source mapping to path and line range

## Phase 3 — Coding workflow
- [ ] Structured task plan and tool schemas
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

## 10-day MVP sequence
1. API, local environment and CI
2. Tree-sitter and repository scanner
3. Chunking, embeddings and pgvector retrieval
4. LangGraph planner/retriever
5. Patch schema, generation and review
6. Isolated test runner integration
7. GitHub App branch/PR adapter with approval gate
8. Dashboard for tasks, events and diffs
9. Tracing and benchmark run
10. Deploy, document, demo and validate.

## Definition of done
A demo task starts from a pinned repository commit, cites relevant source files, produces a valid patch, passes sandboxed tests, requires human approval, and creates a PR only after approval. Record the outcome in a reproducible evaluation run.
