# Security model and production checklist

## Threats
- Prompt injection in source files, comments, READMEs, tests and dependency metadata.
- Malicious generated code, test scripts and package install hooks.
- Credential exfiltration through prompts, logs, environment variables or network calls.
- Cross-tenant repository/index leakage.
- Resource exhaustion, oversized output and infinite agent loops.
- Malicious patches, path traversal, symlink attacks and dependency confusion.

## Mandatory controls
- GitHub App with least-privilege permissions and short-lived installation tokens.
- Per-user/project/repository authorization on every API and background task.
- Never pass secrets into model context or sandbox environment.
- Ephemeral microVM/VM sandbox per task, non-root, read-only base FS, bounded writable workspace.
- Deny network egress by default; use explicit package mirrors/proxies when required.
- CPU, memory, disk, process-count and wall-clock quotas.
- Reject path traversal, symlink escapes, binary/oversized patch targets and changes outside workspace.
- Parse and validate diffs before apply; enforce allowed file types and size limits.
- Require human approval before applying patches to a branch or opening a PR.
- Signed audit trail for approvals, tool calls, patch hashes and PR URLs.
- Rate limits, per-tenant spending caps, request-size limits and abuse monitoring.
- Encrypt data in transit/at rest; establish retention and deletion policies.
- Pin dependencies and scan images/dependencies; run CI and security tests.

## Not production-ready
The initial API uses an in-memory store. The sandbox adapter intentionally refuses to run code. The GitHub writer is an interface only. Do not enable arbitrary code execution or GitHub writes until the controls above are implemented and independently reviewed.
