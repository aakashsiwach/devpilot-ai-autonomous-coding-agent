# Security model and production checklist

## Current protections
- GitHub source access for indexing and patch generation is read-only.
- Repository HEAD must match the indexed commit SHA before generation, apply and publish.
- Repository text and comments are untrusted input; system prompts reject instructions embedded in source.
- No shell, browser, filesystem write, network or GitHub write tools are exposed to the model.
- Only complete, retrieved Python files are eligible patch targets.
- Patch paths must exactly match retrieved paths; additions, deletions and renames are rejected.
- Patch size, target file count and target file size are bounded.
- Proposed source is parsed with Python AST; invalid syntax is rejected.
- A separate AI reviewer call and explicit human approval precede execution.
- Apply-time preparation fetches the approved commit, rejects symlinks, executable file targets and unsafe paths, re-builds the patch from original blobs and rejects a diff/provenance mismatch.
- Sandbox execution is disabled by default. When opted in, the local runner uses a disposable Docker container with no network, no credentials, non-root UID, read-only root filesystem, dropped capabilities, no-new-privileges, 64 MiB tmpfs mounts and CPU/memory/PID/time limits.
- GitHub publishing requires passing sandbox tests and a distinct explicit publish API/UI action. It creates a new task branch and a draft PR, not a default-branch commit.

## Important residual risks
- **Docker socket:** the local API needs access to the Docker daemon to create isolated containers. Anyone who compromises the API container may gain host-level Docker control. Do not enable this configuration on an internet-facing or multi-tenant deployment. Use a remote, separately isolated VM/microVM runner in production.
- **Test dependency gaps:** the sandbox image contains pytest only. It does not download or install project dependencies; tests requiring unbundled libraries will fail. No network is available from the test container.
- **Same-model reviewer:** review is a second call to the same configured model; it is not an independently hosted reviewer.
- **In-memory state:** tasks, approvals, test logs and PR metadata are not durable. Restart loses the audit trail.
- **No API auth/RBAC:** the API has no authentication, tenant ownership or repository-level authorization. Do not expose it publicly.
- **No repair loop/artifacts:** failed tests block PR creation; automatic repair, report artifacts and downloadable test reports are not included.
- **GitHub token:** local publishing uses a fine-grained GITHUB_TOKEN. GitHub App installation-token exchange, webhook validation and branch-protection enforcement remain future work.

## Production requirements
- Add auth, tenant ownership, repository authorization and rate/usage quotas to every API and worker.
- Persist tasks, source hashes, signed human approval records, test results and LangGraph checkpoints in PostgreSQL/object storage.
- Replace Docker socket mode with a dedicated VM/microVM runner, deny egress by default, and enforce disk, CPU, memory, PID and wall-clock quotas.
- Use short-lived, least-privilege GitHub App tokens only in the API publisher; never pass them to sandboxes.
- Make branch protection, repository allowlists and PR policy explicit; keep PRs draft until a maintainer approves.
- Add security tests for prompt injection, traversal, symlinks, malformed archives, dependency hooks, fork bombs, memory/disk exhaustion and container escape boundaries.
