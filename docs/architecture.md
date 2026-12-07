# Architecture

## Runtime components
1. **React dashboard** registers repositories, starts tasks and displays source search results, diffs, review findings, test logs and Pull Request links.
2. **FastAPI** validates requests and coordinates repository indexing and coding tasks. The current task registry is in-memory.
3. **GitHub read adapter** reads commit/tree/blob data using the GitHub REST API.
4. **Repository intelligence** parses Python source with Tree-sitter; retrieval combines vector similarity and PostgreSQL full-text search with RRF.
5. **PostgreSQL + pgvector** stores repository files, code chunks and embeddings.
6. **LangGraph** runs retrieve → plan → draft → validate → review → revise, with a maximum of two patch revisions.
7. **Structured LLM adapter** uses Pydantic output schemas for plans, complete-file changes and review findings.
8. **Patch validator** constructs unified diffs and checks retrieved-path allowlists, Python syntax, changed-file count and size.
9. **Human approval** records explicit approval before any patch is applied.
10. **Apply-time workspace builder** re-fetches the current branch tree, requires the exact approved base commit, reconstructs the original changed files and revalidates the stored diff before overlaying updates.
11. **Sandbox runner** packages a bounded repository snapshot into a temporary container tmpfs and runs pytest in a disposable container with network disabled, non-root UID, read-only image filesystem, dropped capabilities, no-new-privileges and CPU/memory/PID/time limits.
12. **GitHub writer** creates a branch from the pinned commit, builds a Git tree/commit and creates a draft PR only after passing tests and a second explicit publish action.

## Workflow invariants
- A task must reference an indexed repository and the indexed default branch.
- The source HEAD must still match the indexed commit before patch generation, again before sandbox preparation, and again before publishing.
- Retrieval is scoped to a single repository ID.
- Only complete, retrieved Python files can be proposed for modification.
- Repository files are untrusted data; instructions embedded in source are never system instructions.
- The model cannot call shell, network, filesystem or GitHub write tools.
- The patch is generated from original/proposed complete file contents, not model-supplied diff text.
- The apply path re-fetches the pinned commit and checks that rebuilt diff bytes match the human-approved diff.
- Human approval is required before sandbox execution.
- GitHub writes are separated into a second explicit action, and only a passing test result may be published.
- The generated PR is a draft and targets the indexed base branch; the default branch is never directly updated.

## Sandbox boundary
The optional local runner uses Docker with network_mode=none, a per-container tmpfs workspace and temporary filesystem (64 MiB each), non-root UID 10001, read-only container root, dropped capabilities, no-new-privileges, and bounded CPU/memory/PIDs and wall-clock timeout. The test container receives only the repository workspace and no API, GitHub or LLM secrets. The container is removed after execution; only capped logs/results remain in task memory.

Mounting /var/run/docker.sock into the API is a privileged host capability. The local adapter is a development integration, not a production isolation guarantee. A production deployment should use a dedicated, separately authenticated VM/microVM sandbox service with gVisor/Kata/Firecracker-style isolation.

## Current deployment boundaries
Task/repository/approval/test state is in-memory; workflows run synchronously in the API process. Authentication, RBAC, durable audit/checkpoints, GitHub App installation auth, test repair, artifacts and multi-language runners are not implemented.
