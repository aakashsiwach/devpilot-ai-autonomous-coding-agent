# Delivery plan

## Phase 1 — Foundation
- [x] Repository scaffold, API skeleton and frontend shell
- [x] PostgreSQL schema for repository files, code chunks and embeddings
- [x] LangGraph state graph skeleton
- [x] Tree-sitter parser
- [x] Sandbox and GitHub integration boundaries
- [x] Additive PostgreSQL records for task snapshots, approvals, audit, test results, artifacts, grants, webhooks and usage
- [x] Opt-in GitHub OAuth session, repository-role checks, CSRF guard and Redis rate limiter
- [ ] Production user/tenant lifecycle, repository grant administration UI and security review

## Phase 2 — Repository intelligence
- [x] Secure GitHub REST source reader (HTTPS GitHub.com only; read-only)
- [x] Recursive tree retrieval with truncated-tree protection
- [x] Conservative multi-language source allowlist, secret/generated-folder filters and file-size limits
- [x] Syntax-aware Tree-sitter chunks with symbol and line metadata for Python, Java, JavaScript, TypeScript and Ruby
- [x] SHA-256 incremental file detection and stale-file removal
- [x] OpenAI embedding adapter with 1536-dimension validation
- [x] PostgreSQL + pgvector persistence and HNSW index
- [x] Repository-scoped dense + full-text retrieval
- [x] Reciprocal Rank Fusion and lexical-overlap reranking
- [x] Index status, structure and search API routes
- [x] Dashboard controls for indexing and code search
- [x] Move repository indexing jobs to the durable PostgreSQL/Celery queue (with a legacy compatibility path)
- [x] Add Java, JavaScript/TypeScript and Ruby Tree-sitter parsers
- [x] Persist repository-local symbol definitions, import/call references and resolved cross-file relationships; expose graph retrieval
- [ ] Add labeled retrieval evaluation fixtures and report results

## Phase 3 — Coding workflow
- [x] Commit-pinned retrieval context for coding tasks
- [x] Structured planner and patch schemas
- [x] Complete-file model patch proposals and unified diff generation
- [x] Retrieved-path allowlist, language-aware Tree-sitter syntax validation, file-size and changed-file validation for Python, Java, JavaScript, TypeScript/TSX and Ruby
- [x] Separate structured AI review and bounded revision loop
- [x] Human review UI to inspect, approve or reject diffs
- [x] PostgreSQL task snapshots and versioned approval-by-patch-hash records
- [x] Durable LangGraph PostgreSQL checkpoint adapter and interrupted-task resume endpoint
- [x] Add separately configured HTTPS OpenAI-compatible reviewer endpoint/model/credential with strict no-fallback behavior
- [ ] Add labeled reviewer benchmark cases, calibration scoring and quality/consistency baseline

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
- [x] External VM/microVM runner client contract with bounded workspace, logs and artifact validation
- [x] Validate exact-version SHA-256-pinned requirements manifests and send normalized offline dependency profiles
- [x] Database-backed execution logs and artifact metadata/download routes
- [x] Bounded test-failure repair proposal; every revised patch resets approval and requires a new human decision
- [ ] Deploy and independently security-test the remote VM/microVM executor
- [ ] Provision trusted immutable wheelhouses per project/Python runtime and enforce binary-only offline installs in the remote executor
- [x] Derive deterministic, fixed allowlisted sandbox test profiles for pytest, Node.js, TypeScript, Maven/Gradle, Java compile and Ruby; do not accept model-supplied commands
- [x] Integrate profile IDs into local and remote sandbox request/response paths with unit coverage
- [ ] Provision and attest immutable offline dependency bundles/caches for npm, Maven/Gradle and Ruby in addition to hashed Python wheels
- [ ] Adversarial guest-escape, egress, disk exhaustion and resource-exhaustion tests

## Phase 5 — Production readiness
- [x] GitHub App short-lived installation-token provider with per-repository scopes
- [x] OAuth authorization-code flow with PKCE and signed API session cookies
- [x] GitHub webhook HMAC verification and delivery idempotency
- [x] PR lifecycle, review and check-state capture
- [x] Repository roles (viewer/developer/maintainer/owner) and API authorization hooks
- [x] Redis fixed-window rate limiting
- [x] Langfuse callback integration and token/cost estimate collection
- [x] Agent metrics endpoint for patch/test success, repair count, usage and estimated cost
- [ ] Add labeled code-generation benchmark datasets, offline regression scoring and reviewer calibration
- [ ] Configure real GitHub App/OAuth credentials, permissions, installation and webhook subscriptions
- [ ] Enforce tenant-level retention, quotas and membership lifecycle
- [ ] Add budget enforcement, alerting, dashboards and operational SLOs
- [ ] Add load, failover, backup/restore and security tests against deployed services
- [ ] Production deployment hardening, secret management and incident/recovery runbooks

## Phase 6 — Durable worker execution
- [x] PostgreSQL execution-job ledger with task-scoped idempotency keys and bounded retry policy
- [x] Atomic worker leases, duplicate-delivery rejection and stale-lease recovery
- [x] Celery Beat dispatcher that rediscovers queued work after broker/API interruptions
- [x] Dedicated coding-task worker; the API returns HTTP 202 and exposes job status
- [x] Refresh task snapshots from PostgreSQL so API replicas observe worker updates
- [x] Move repository indexing from FastAPI BackgroundTasks to the durable PostgreSQL/Celery queue
- [ ] Verify worker crash/restart, Redis outage/recovery, lease expiry and duplicate delivery against deployed services
- [ ] Run load, failover, backup/restore and SLO tests for the queue

## Phase 7 — Multi-language repository intelligence
- [x] Tree-sitter parsers and syntax-aware chunks for Python, Java, JavaScript, TypeScript/TSX and Ruby
- [x] Multi-language file allowlist with existing sensitive/generated path and size restrictions
- [x] Persist code symbol definitions with file/path/language/line metadata
- [x] Persist import/call references and resolve unambiguous repository-local targets
- [x] Graph-augmented retrieval after dense/lexical RRF ranking
- [x] Repository graph inspection API and API documentation
- [x] Additive Phase 7 SQL migration and startup migration for existing Phase 6 execution-job tables
- [x] Extend code patch generation, Tree-sitter syntax validation, commit-pinned workspace reconstruction and isolated test-profile selection to Java, JavaScript/TypeScript and Ruby
- [ ] Add labeled retrieval evaluation fixtures, hit-rate/MRR/nDCG scoring and baseline reports

## Phase 8 — Evaluation, review and operational governance
- [ ] Add labeled retrieval fixtures and report Recall@k, hit-rate, MRR and nDCG by language
- [ ] Add labeled code-generation benchmark fixtures and offline regression scoring
- [x] Add separately configured HTTPS OpenAI-compatible reviewer endpoint/model/credential with strict no-fallback behavior
- [ ] Add labeled reviewer benchmark cases, calibration scoring and quality/consistency baseline
- [ ] Add database-backed tenant/project ownership and user/membership lifecycle
- [ ] Add repository grant administration and audit UI/API
- [ ] Enforce per-tenant task/token/storage quotas, retention and deletion workflows
- [ ] Enforce model/provider budgets and stop/circuit-breaker behavior before spend limits are exceeded
- [ ] Add operational dashboards, alerts, queue lag/error rates and SLO instrumentation
- [ ] Add deployed backup/restore, failover, load, recovery and security runbooks

## Definition of done
A demo task starts from a pinned repository commit, produces a validated AI-reviewed patch, requires human approval, passes an isolated project test profile, and creates a draft PR only after a separate explicit publish action. Persist approvals, traces, logs, artifacts and evaluation outcomes so the run can be reproduced.
