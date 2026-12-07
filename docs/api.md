# API reference (v1)

Interactive OpenAPI docs are available at `/docs` while the backend is running.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Service health |
| POST | `/api/v1/repositories` | Register a GitHub HTTPS repository URL |
| POST | `/api/v1/repositories/{id}/index` | Start background indexing |
| GET | `/api/v1/repositories/{id}/index` | Read indexing status, commit and file/chunk counts |
| GET | `/api/v1/repositories/{id}/structure` | List indexed source files |
| POST | `/api/v1/repositories/{id}/search` | Hybrid semantic + lexical code search |
| POST | `/api/v1/tasks` | Create a coding task |
| GET | `/api/v1/tasks/{id}` | Task and workflow status |
| GET | `/api/v1/tasks/{id}/plan` | Task plan |
| GET | `/api/v1/tasks/{id}/diff` | Diff, complete proposed files and AI review |
| GET | `/api/v1/tasks/{id}/events` | Server-Sent Events |
| POST | `/api/v1/tasks/{id}/run` | Run the retrieval/plan/patch/validation/review workflow |
| POST | `/api/v1/tasks/{id}/approve` | Record human approval of an AI-reviewed patch |
| POST | `/api/v1/tasks/{id}/reject` | Reject the proposed patch |

## Create task
```json
{
  "repository_id": "repository-uuid",
  "description": "Fix expired JWT acceptance and add regression coverage"
}
```

The task uses the repository's indexed default branch. A different base branch is rejected until branch-specific indexing is implemented.

## Run coding agent
```http
POST /api/v1/tasks/{task_id}/run
```

Preconditions:
- Repository is indexed.
- The repository HEAD still matches the stored indexed commit SHA.
- The selected task branch is the indexed default branch.
- OpenAI embedding and chat credentials are configured.

The workflow performs repository-scoped retrieval, creates a structured plan, proposes changes to up to three complete retrieved Python files (each at most 18 KB), generates a unified diff, validates the patch, and invokes a separate AI reviewer. At most two revisions are attempted.

## Inspect proposed patch
```http
GET /api/v1/tasks/{task_id}/diff
```

Returns:
- `base_commit_sha`
- `plan`
- `diff`
- `patch_files`
- `review` and `review_approved`
- `revision_count`
- `retrieved_paths`
- `errors`

## Human approval
```json
POST /api/v1/tasks/{task_id}/approve

{"comment":"Reviewed the diff and approve the proposal"}
```

Approval changes the task status to `approved`; it does **not** apply files, execute tests, push a branch or create a Pull Request. Those capabilities belong to later phases.

## Task lifecycle
`queued → running → waiting_approval → approved`

A retrieval, model, validation or review failure results in `failed`. Human rejection results in `rejected`.

## Limitations
- Repository and task registry is in-memory; restart loses task/approval state.
- Authentication and RBAC are not implemented; do not expose this API publicly.
- Indexing and coding workflows currently execute in the API process, not Celery.
- Patch execution, test running, filesystem writes and GitHub PR publishing are intentionally disabled.
