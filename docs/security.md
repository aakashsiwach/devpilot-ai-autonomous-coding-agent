# Security model and production checklist

## Current Phase 3 protections
- GitHub source access remains read-only.
- Repository HEAD must match the indexed commit SHA before source is supplied to the model.
- Repository text and code comments are untrusted input; system prompts explicitly reject instructions embedded in repository content.
- No shell, browser, filesystem write, network or GitHub write tools are exposed to the model.
- Only complete, retrieved Python files are eligible patch targets.
- Patch paths must exactly match retrieved paths; additions, deletions and renames are rejected.
- Patch size, target file count and target file size are bounded.
- Proposed source is parsed with Python AST; invalid syntax is rejected.
- A separate AI reviewer call and a human approval gate precede any future apply operation.
- Revision attempts are capped at two.

## Remaining risks / missing controls
- The reviewer currently uses a second call to the same configured model; it is not a separately hosted independent reviewer.
- AST parsing does not execute tests, prove runtime behavior or detect all security defects.
- The API has no authentication/RBAC and stores tasks, repository registrations and approvals in memory.
- Patch application, worktree isolation and source checksum verification at apply time are not implemented.
- The sandbox adapter still refuses to execute code.
- GitHub App authorization, branch protection checks and PR publishing are not implemented.
- Rate limits, per-tenant budgets, durable audit, retention controls and deployment secrets management are not complete.

## Required before production
- Add authentication, tenant ownership and repository-level authorization to every API and worker job.
- Persist task state, graph checkpoints, patch hashes and signed human approval records.
- Apply patches only to disposable, isolated workspaces after re-verifying the base commit and original file checksums.
- Use ephemeral microVM/VM execution for untrusted tests, non-root, read-only base filesystem, bounded writable workspace and egress denied by default.
- Enforce CPU, memory, disk, process-count and wall-clock quotas.
- Keep tokens out of prompts and sandboxes; use short-lived least-privilege GitHub App tokens.
- Require explicit approval before branch pushes or PR creation.
- Add security testing for prompt injection, path traversal, symlinks, malformed patches, dependency hooks and resource exhaustion.
