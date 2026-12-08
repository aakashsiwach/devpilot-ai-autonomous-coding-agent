# Phase 4 — Validation and GitHub publishing

Phase 4 is merged to `main`. It adds an opt-in local Docker sandbox and a draft Pull Request publisher.

## Validation lifecycle

1. The Phase 3 model workflow generates a source-grounded patch, validates it and passes AI review.
2. A human explicitly approves the patch.
3. The user starts test execution through the API.
4. DevPilot re-fetches the repository tree and requires the branch to remain at the approved base commit.
5. It rebuilds the original and proposed changed-file contents, re-runs patch validation and verifies the reconstructed diff exactly matches the approved diff.
6. The approved workspace is packaged with path, per-file, file-count and total-byte limits.
7. The local runner starts a fresh container with network disabled, no secrets, non-root UID, read-only root FS, dropped capabilities, no-new-privileges, tmpfs workspace, and CPU/memory/PID/time limits.
8. A passing result allows the task to complete. Failing tests and timeouts block GitHub publication.
9. A separate user action creates blobs/tree/commit on a task branch and a draft PR. The default branch is never directly updated.

## Limits and local mode

- Up to 200 workspace files, 250 KB per file and 8 MB total.
- Up to three changed Python files from the Phase 3 retrieved-path allowlist.
- Sandbox image includes pytest only. It does not install repository dependencies or have egress.
- Local Docker is disabled by default. On a trusted dev host, opt in with:
  `docker compose -f docker-compose.yml -f docker-compose.sandbox.yml up --build`
- The Compose override mounts the Docker socket into the API. Docker socket access is effectively host-level privilege; do not use it for public or multi-tenant deployment.

## Phase 5 extensions

The Phase 5 branch adds a remote sandbox client contract, test-result/log and artifact persistence, bounded repair proposal with fresh human approval, GitHub App scoped tokens, OAuth/RBAC/rate limiting and webhooks. It does not provision the external VM/microVM service. See [remote sandbox contract](remote-sandbox-contract.md) and [implementation plan](implementation-plan.md).
