# API reference (v1)

Interactive OpenAPI docs are available at /docs while the backend is running.

| Method | Path | Description |
|---|---|---|
| GET | /api/v1/health | Service health and sandbox-enabled flag |
| POST | /api/v1/repositories | Register a GitHub HTTPS repository URL |
| POST | /api/v1/repositories/{id}/index | Start background indexing |
| GET | /api/v1/repositories/{id}/index | Read indexing status, commit and file/chunk counts |
| GET | /api/v1/repositories/{id}/structure | List indexed source files |
| POST | /api/v1/repositories/{id}/search | Hybrid semantic + lexical code search |
| POST | /api/v1/tasks | Create a coding task |
| GET | /api/v1/tasks/{id} | Task and workflow status |
| GET | /api/v1/tasks/{id}/plan | Task plan |
| GET | /api/v1/tasks/{id}/diff | Diff, patch, review, approval, test and PR metadata |
| GET | /api/v1/tasks/{id}/events | Server-Sent Events |
| POST | /api/v1/tasks/{id}/run | Retrieve, plan, draft, validate and AI-review a patch |
| POST | /api/v1/tasks/{id}/approve | Record explicit human approval |
| POST | /api/v1/tasks/{id}/execute | Re-validate pinned source and run tests in isolated Docker |
| POST | /api/v1/tasks/{id}/publish | Create a branch, commit and draft PR after tests pass |
| POST | /api/v1/tasks/{id}/reject | Reject the proposed patch |

## Run coding agent
POST /api/v1/tasks/{task_id}/run

Preconditions:
- Repository is indexed and the repository HEAD still matches the indexed commit SHA.
- The selected task branch is the indexed default branch.
- OpenAI embedding and chat credentials are configured.

The workflow retrieves repository context, creates a structured plan, proposes changes to up to three complete retrieved Python files (each at most 18 KB), generates a unified diff, validates it, and invokes a separate AI reviewer. At most two revisions are attempted. A successful proposal enters waiting_approval.

## Approve patch
~~~json
POST /api/v1/tasks/{task_id}/approve

{"comment":"Reviewed the diff and approve the proposal"}
~~~

This records an approval timestamp and comment in the in-memory task record. It does not yet execute code or create GitHub commits.

## Execute approved patch
POST /api/v1/tasks/{task_id}/execute

Requirements:
- Task status is approved, with a valid human approval timestamp and AI-reviewed patch.
- auto_test=true.
- SANDBOX_ENABLED=true and the API has access to a local Docker daemon.
- The current default branch is still at the exact approved base commit.

The server re-fetches the repository tree, reconstructs original changed files, validates the patch again and checks that the rebuilt diff exactly matches the approved diff. It packages Python files and selected test configuration into a bounded disposable workspace and runs python -m pytest -q.

Workspace limits: 200 eligible files, 250 KB per file and 8 MB total. The sandbox has no network and no repository dependency installation. The result includes exit code, timeout, duration and bounded logs. Non-zero exit, no tests collected, missing dependencies and timeout all block publishing.

Enable local Docker mode on a trusted development host:
~~~bash
docker compose -f docker-compose.yml -f docker-compose.sandbox.yml up --build
~~~

## Publish tested patch
POST /api/v1/tasks/{task_id}/publish

Requires human approval and a successful sandbox result. GitHub token permissions must allow contents writes and Pull Request creation. The adapter:
1. Confirms the base branch still points to the approved commit.
2. Creates blobs, a Git tree and a commit with the approved commit as parent.
3. Creates a task-specific branch.
4. Opens a draft Pull Request against the selected base branch.

The default branch is never directly updated. The endpoint does not merge the Pull Request.

## Task lifecycle
queued → running → waiting_approval → approved → testing → completed

A failed model, validation or sandbox execution moves the task to failed. Human rejection moves it to rejected. A transient publishing state is used while GitHub creates the branch and draft PR.

## Limitations
- Repository/task/approval/test state is in-memory and is lost on API restart.
- The Docker socket is a privileged host capability; use the local runner only on a trusted development host.
- The sandbox includes pytest only and cannot install project dependencies without network.
- No automated test repair, downloadable artifacts, GitHub App auth, webhook validation, API auth/RBAC, or durable audit/checkpoints.
