# DevPilot AI — Autonomous Software Engineering Agent

DevPilot is a human-supervised AI coding-agent project. It retrieves relevant code from a GitHub repository, plans a change, proposes and reviews a patch, applies the approved change in a disposable test container, runs Python tests, and can publish a draft Pull Request after passing tests.

> **Current status:** Phases 1–3 are implemented. Phase 4 adds an opt-in isolated Docker test runner, apply-time source verification, test logs, and a draft-PR publishing path. Live end-to-end tests against a connected OpenAI account, Docker daemon, and GitHub token still need to be run in your environment.

## Implemented capabilities
- FastAPI APIs for repository registration, indexing, semantic/keyword code search and coding tasks.
- Read-only GitHub source retrieval pinned to an indexed commit.
- Python-only Tree-sitter parsing and symbol-aware chunking.
- SHA-256 incremental indexing and pgvector embeddings.
- Repository-scoped hybrid retrieval with Reciprocal Rank Fusion and lexical reranking.
- LangGraph workflow: retrieve → plan → generate patch → validate → AI review → bounded revision.
- Pydantic structured outputs for plans, file changes and review findings.
- Unified diffs generated from original and proposed complete file contents.
- Patch guards: retrieved-path allowlist, Python-only targets, syntax validation, file/patch size limits and maximum changed-file count.
- Human approval/rejection UI for AI-reviewed patches.
- Apply-time re-fetch of the pinned source commit and diff/provenance revalidation.
- Disposable Docker test container with network disabled, non-root user, read-only base filesystem, dropped Linux capabilities, no-new-privileges, bounded tmpfs filesystems, and CPU, memory, process-count, and time limits.
- Test outcome and bounded logs exposed in the API and dashboard.
- GitHub branch/commit creation and draft Pull Request publishing, behind a separate explicit publish action and passing-test gate.
- React + TypeScript dashboard, Docker Compose and GitHub Actions CI.

## Architecture
React dashboard → FastAPI → LangGraph/RAG → patch validator → human approval → pinned snapshot apply → isolated pytest container → explicit draft-PR publish

See docs/architecture.md, docs/phase-2-indexing.md, docs/phase-3-coding-workflow.md, docs/phase-4-validation-github.md, docs/security.md, docs/api.md, and docs/implementation-plan.md.

## Quick start
Requirements: Docker Engine/Desktop with Compose.

1. Copy configuration: cp .env.example .env.
2. Set OPENAI_API_KEY for embeddings and ChatOpenAI structured-output calls.
3. Set GITHUB_TOKEN for private repository reads and draft-PR writes. Use a fine-grained token with only the required repository contents and pull-request permissions. Production should use short-lived GitHub App installation tokens.
4. Start the regular API and database stack: docker compose up --build.
5. API docs: http://localhost:8000/docs
6. Frontend: http://localhost:5173

### Enable local sandbox execution
Sandboxing is **off by default**. On a trusted development machine with Docker Engine, start the stack with the opt-in override:

~~~bash
docker compose -f docker-compose.yml -f docker-compose.sandbox.yml up --build
~~~

The override mounts the host Docker socket into the API container. Docker socket access is effectively host-level privilege; do not enable this mode for an internet-facing or multi-tenant deployment. For production, replace it with a dedicated remote VM/microVM runner (for example, Firecracker, Kata Containers or gVisor-backed infrastructure) and an authenticated runner API.

The first sandbox execution builds backend/sandbox_image/Dockerfile. The runtime container has no network, no secrets, a read-only root filesystem, per-container tmpfs mounts (64 MiB each for the workspace and temporary files), a non-root UID, dropped capabilities and bounded resources. The test container is removed after each run.

### Run the workflow
1. Register and index a Python GitHub repository.
2. Create a task against the indexed default branch.
3. Click **Run coding agent** and inspect the plan, retrieved paths, review findings and diff.
4. Click **Approve patch**.
5. Click **Apply approved patch & run tests**. DevPilot re-fetches the approved commit, validates the stored diff against the original blobs, overlays the approved file contents into a temporary workspace, and runs python -m pytest -q inside the isolated container.
6. When tests pass, click **Create draft Pull Request**. DevPilot creates a task branch from the pinned base commit, commits the patch, verifies the base branch has not moved, and opens a draft PR. The default branch is not modified.

Run backend tests: cd backend && pytest.

## Phase 4 boundaries and limitations
- The runner includes pytest but does not install repository dependencies. Its network is disabled, so tests that require third-party packages not present in the runner image will fail as missing-dependency errors. Extend the trusted sandbox image or add an approved offline dependency cache for those projects; do not enable unrestricted network access.
- The test workspace includes Python files plus selected Python test configuration and requirements manifests, with limits of 200 eligible files, 250 KB per file and 8 MB total. It intentionally excludes secrets, hidden directories, symlinks, generated folders and non-Python source.
- A failing/timeout test run blocks PR publication. The bounded repair loop is not implemented yet; changed patches require a fresh AI/human review cycle.
- PRs are draft-only. The GitHub integration uses GITHUB_TOKEN; GitHub App installation auth, webhooks, automatic merge, and branch-protection/ruleset enforcement remain future work.
- Test logs are retained in in-memory task state. There are no downloadable artifacts or durable execution records.
- Repository/task API registry, approval state and test results remain in memory. API restart loses them; do not treat this as an auditable production approval system.
- Authentication, tenant isolation and repository-level RBAC are not implemented. Do not expose this development API publicly.
- The reviewer is a separate structured LLM call using the configured model, not an independently hosted model.
- Source indexing and patch proposals are Python-only. Up to three retrieved Python files can be changed, each at most 18 KB in the patching context.
- Indexing/coding runs in the API process rather than durable Celery/LangGraph workers.

## Security notes
- Repository content is untrusted input; the agent is instructed not to follow instructions embedded in source files.
- Test code is arbitrary untrusted code. It only runs after human approval in a disposable, network-disabled container with constrained resources and no application/GitHub/OpenAI secrets.
- The local Docker socket integration is a privileged development mode, not a strong multi-tenant security boundary. Use a separate VM/microVM runner in production.
- GitHub writes happen only after a separate publish action and a passing sandbox test result. The writer creates a branch from the approved base commit and a draft PR; it does not push to the default branch.

## License
MIT — see LICENSE.
