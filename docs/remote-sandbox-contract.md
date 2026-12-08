# Remote sandbox execution contract

DevPilot includes an HTTPS client adapter; this repository does **not** provision a VM, microVM, Firecracker/Kata/gVisor cluster, dependency cache fleet or production remote executor. Do not set `SANDBOX_BACKEND=remote` until an independently operated service meeting this contract has been deployed and security-tested.

## Request

The API makes an authenticated HTTPS request:

`POST {SANDBOX_REMOTE_URL}/v1/execute`

`Authorization: Bearer <SANDBOX_REMOTE_TOKEN>`

The request contains a bounded commit-pinned workspace, dependency metadata, fixed test-profile identifiers and resource hints. The LLM cannot supply a command.

```json
{
  "files": {
    "src/module.py": "def value(): return 1",
    "tests/test_module.py": "from src.module import value\ndef test_value(): assert value() == 1",
    "requirements.txt": "requests==2.32.3 --hash=sha256:<64-hex-wheel-hash>",
    "package.json": "{\"scripts\":{\"test\":\"node --test\"}}",
    "package-lock.json": "{\"lockfileVersion\":3}"
  },
  "dependencies": [
    {
      "name": "requests",
      "version": "2.32.3",
      "sha256_hashes": ["<64-hex-wheel-hash>"],
      "source_manifest": "requirements.txt"
    }
  ],
  "dependency_profile_sha256": "<sha256-of-normalized-python-requirements>",
  "dependency_install_policy": {
    "mode": "offline-wheelhouse-only",
    "require_hashes": true,
    "allow_source_distributions": false,
    "allow_network": false
  },
  "test_profiles": [
    {"id": "python-pytest"},
    {"id": "node-package-test"}
  ],
  "test_command": ["devpilot-profile-runner"],
  "limits": {
    "timeout_seconds": 90,
    "network": "disabled",
    "memory": "512m",
    "cpus": 1.0,
    "pids": 64
  }
}
```

The adapter accepts 1–200 files, at most 250 KB per file and 8 MB total. Workspace paths are validated before submission. The Python requirements parser rejects unpinned versions, markers, extras, direct URLs, VCS, pip options, nested includes and unhashed packages. No GitHub, OpenAI, database or application credentials are included in the workspace payload.

The sample JSON is illustrative: the actual request's `files` map contains full text content, not encoded JSON strings.

## Approved test profiles

The API selects profile IDs deterministically from the commit-pinned workspace. The remote executor must implement exactly these IDs and reject all unknown IDs:

| Profile ID | Fixed operation |
|---|---|
| `python-pytest` | `python -m pytest -q -p no:cacheprovider` |
| `node-package-test` | `npm test` |
| `node-test` | `node --test` |
| `typescript-test` | `tsx --test` |
| `java-maven-test` | `mvn --offline -B -ntp test` |
| `java-gradle-test` | `gradle --offline test` |
| `java-compile` | `javac -proc:none` over the explicit validated source path list |
| `ruby-bundle-test` | `bundle exec rake test` |
| `ruby-minitest` | fixed Ruby Minitest loader |

The local sandbox maps these profile IDs to static argument arrays and calls subprocess with `shell=False`. For Java compile mode, source paths are passed as separate validated arguments. The compatibility `test_command` field is a fixed token and must not be interpreted as a user-supplied command.

## Dependency cache contract

This repository does not install project dependencies in the local sandbox and does not yet ship a production remote dependency-cache service. The external executor must:

- Build immutable, versioned cache images or artifact sets outside the tenant job.
- For Python, verify exact versions and SHA-256 wheel hashes before installing with no index/network, require-hashes and binary-only options.
- For Node.js, use the committed package lock and verify package integrity metadata before using the prebuilt npm cache.
- For Maven/Gradle, reject dynamic/range versions and key a prebuilt dependency cache to the complete dependency manifest/lock profile.
- For Ruby, require a committed `Gemfile.lock` and use a verified offline gem cache.
- Reject missing lockfiles, unresolved versions, missing cache entries and all network-based fallbacks.
- Never run dependency install hooks or source builds outside the isolated guest. Dependency install and tests must happen within the job's disposable sandbox.

The cache image/digest and dependency profile digest should be included in signed execution metadata and returned with the job result.

## Response

```json
{
  "exit_code": 0,
  "timed_out": false,
  "duration_seconds": 3.24,
  "stdout": "2 passed in 0.12s",
  "stderr": "",
  "profiles": ["python-pytest", "node-package-test"],
  "artifacts": [
    {
      "filename": "test-report.xml",
      "media_type": "application/xml",
      "content_base64": "..."
    }
  ]
}
```

The client caps output at 60 KB per stream, permits up to five artifacts, validates artifact filenames and base64, and caps each decoded artifact at 3 MB. Logs are written to PostgreSQL with the test-run result. Artifacts are persisted as content-addressed records and can be listed/downloaded through task-scoped API routes. For a high-volume production deployment, replace database blob storage with a private object store and persist only checksums and object keys.

## Required executor-side controls

The executor must enforce, not merely trust, the request's limits and test-profile allowlist:

- Create a fresh disposable VM/microVM per execution; never run tenant code in the API or worker process.
- Use a read-only base image, non-root UID, minimal capabilities, seccomp/AppArmor or equivalent, and a bounded ephemeral workspace.
- Deny outbound network by default at the hypervisor/VPC/firewall layer. Do not rely only on a container flag.
- Do not mount the Docker socket or host paths, and do not forward GitHub, OpenAI, database or cloud credentials.
- Enforce hard wall-clock, CPU, memory, disk, PID and output-size limits outside the guest.
- Validate each profile identifier and its fixed invocation. Reject arbitrary commands, shell fragments and extra arguments.
- Verify the caller token, rate limit requests, reject replayed job IDs, and isolate tenants/VM metadata.
- Destroy the VM and all writable disks after completion, including on timeout or service failure.
- Return logs and artifacts only from that execution, sanitize filenames/content types, and apply retention policies.
- Emit signed execution metadata with runner version, image digest, dependency cache digest, resource limits and job ID for audit.

Before enabling remote execution, run adversarial tests for guest escape, disk exhaustion, fork bombs, pathological output, malicious archives, dependency install hooks, and token disclosure. A response claiming `network=disabled` is not a substitute for verifying the infrastructure policy.
