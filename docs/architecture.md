# Architecture

## Runtime components

1. **React dashboard** registers repositories, starts tasks and shows plans, diffs, review findings, execution logs, artifacts and Pull Request metadata.
2. **FastAPI** validates requests and coordinates indexing and coding tasks.
3. **GitHub App integration** requests short-lived per-repository installation tokens with only required read/write permissions; the fine-grained PAT is a local fallback.
4. **GitHub webhook receiver** validates HMAC-SHA256 signatures, deduplicates delivery IDs and updates PR, review and check status.
5. **Repository intelligence** reads GitHub commits/trees/blobs, parses Python source with Tree-sitter and uses pgvector + PostgreSQL full-text retrieval with RRF.
6. **PostgreSQL persistence** stores repository index data, task snapshots, approval records keyed by patch hash, audit events, test results/logs, artifact content, repository grants, webhook deliveries and token usage.
7. **LangGraph** runs retrieve → plan → draft → validate → review → revise. With PostgreSQL checkpointing enabled, each task uses its ID as thread ID and can resume from the last durable checkpoint.
8. **LLM observability** optionally attaches Langfuse callbacks and collects input/output tokens and model-price-based cost estimates.
9. **Patch validator** enforces retrieved-path allowlists, Python syntax, changed-file count, diff size and source provenance.
10. **Human approval** is required before test execution. A repair proposal is a new patch version and invalidates the previous approval.
11. **Sandbox adapter** can use the local development Docker runner or an authenticated HTTPS remote runner contract. The remote executor must own VM/microVM lifecycle and isolation.
12. **GitHub publisher** checks repository write permission and reports branch-protection status, creates a task branch/commit and opens a draft PR after passing tests and a separate explicit publish action.

## Workflow invariants

- A task is pinned to the indexed default-branch commit. Source HEAD must still match before generation, sandbox preparation and publishing.
- Retrieval is repository-scoped and patch targets are complete retrieved Python files only.
- Repository files, test output and remote runner artifacts are untrusted data.
- The model cannot directly call shell, network, filesystem or GitHub write tools.
- Patch diffs are derived from complete file contents, validated and reconstructed at execution time.
- A human approves each patch version before test execution. A failed test never auto-approves a revised patch.
- GitHub write is a separate explicit action; the resulting PR is draft-only and is not auto-merged.

## Sandbox boundary

The local Docker runner is opt-in, network-disabled and resource-limited, but requires access to the host Docker daemon and is not a multi-tenant security boundary.

The remote runner client sends only a bounded source workspace and fixed pytest command over HTTPS. The separate executor must create a disposable VM/microVM, enforce egress denial and CPU/memory/PID/disk/time/output quotas outside the guest, avoid host mounts and secrets, and destroy the VM and writable disks after every execution. This repository does not deploy that executor. See [remote sandbox contract](remote-sandbox-contract.md).

## Deployment boundaries

The task API path remains synchronous; the existing Celery worker is not yet the durable coding-execution queue. Configure real database credentials, backups, OAuth/GitHub App credentials, webhook subscriptions, remote runner infrastructure, secrets, retention and alerting before production. See [security](security.md) and [implementation plan](implementation-plan.md).
