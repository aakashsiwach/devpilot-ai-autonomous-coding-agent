# Phase 4 — Validation and GitHub publishing

## Workflow
1. The Phase 3 model workflow generates a source-grounded patch, validates it and passes AI review.
2. A human reviews the diff and explicitly approves the patch.
3. The user separately starts the test step.
4. DevPilot fetches the current branch snapshot and requires that its commit SHA is still the approved base commit.
5. It loads regular non-executable Python files and selected test configuration into a bounded workspace. Secrets, hidden folders, symlinks, generated directories and non-Python source are excluded.
6. It fetches original versions of changed files from the pinned commit, re-runs the patch validator and reconstructs the unified diff. The operation stops unless the reconstructed diff exactly matches the approved diff.
7. Approved content is overlaid into a disposable container tmpfs workspace.
8. The container runs pytest with no shell, no network, no secrets, non-root UID, read-only container root, dropped capabilities, no-new-privileges, tmpfs-only temporary files, and CPU/memory/PID/time quotas.
9. A passing result moves the task to completed; a failed or timed-out result blocks publication.
10. A separate user action publishes the passing patch. DevPilot verifies the branch is still at the approved base SHA, creates blobs/tree/commit on a task branch and opens a draft PR. It never updates the default branch.

## Local Docker configuration
Execution is disabled by default. On a trusted development machine:
~~~bash
docker compose -f docker-compose.yml -f docker-compose.sandbox.yml up --build
~~~

The override mounts /var/run/docker.sock into the API container. This is a privileged host capability. Do not deploy it to the public internet or a multi-tenant environment. Production should use a dedicated, authenticated remote VM/microVM execution service.

## Limits
- Up to 200 workspace files.
- 250 KB per file, 8 MB total source snapshot.
- Up to three changed, non-executable Python files from the Phase 3 retrieved-path allowlist.
- Default pytest timeout: 90 seconds; memory 512 MB; CPU quota 1 core; process cap 64.
- Workspace and /tmp are independent 64 MiB tmpfs mounts.
- Sandbox image includes pytest only. It does not install repository dependencies or have egress.
- Logs are stored in task memory and capped; no downloadable test artifacts yet.
- Failed tests are not auto-repaired. Any subsequent patch must be reviewed and approved again.

## API
- POST /api/v1/tasks/{id}/execute — run tests after approval.
- POST /api/v1/tasks/{id}/publish — create branch/commit/draft PR after a passing result.

GitHub publishing requires a fine-grained GITHUB_TOKEN with contents and pull-request write permissions. Use GitHub App installation tokens in production.
