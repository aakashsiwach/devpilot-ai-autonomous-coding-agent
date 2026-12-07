# Remote sandbox execution contract

DevPilot's Phase 5 code adds a client adapter; it does **not** provision a VM, microVM, Firecracker/Kata/gVisor cluster, or a remote executor. Do not set `SANDBOX_BACKEND=remote` until an independently operated service meeting this contract has been deployed and security-tested.

## Request

The API makes an authenticated HTTPS request:

`POST {SANDBOX_REMOTE_URL}/v1/execute`

`Authorization: Bearer <SANDBOX_REMOTE_TOKEN>`

```json
{
  "files": {
    "src/module.py": "def value(): return 1",
    "tests/test_module.py": "from src.module import value\ndef test_value(): assert value() == 1",
    "requirements.txt": "requests==2.32.3 --hash=sha256:<64-hex-wheel-hash>"
  },
  "dependencies": [
    {
      "name": "requests",
      "version": "2.32.3",
      "sha256_hashes": ["<64-hex-wheel-hash>"],
      "source_manifest": "requirements.txt"
    }
  ],
  "dependency_profile_sha256": "<sha256-of-normalized-dependency-list>",
  "dependency_install_policy": {
    "mode": "offline-wheelhouse-only",
    "require_hashes": true,
    "allow_source_distributions": false,
    "allow_network": false
  },
  "limits": {
    "timeout_seconds": 90,
    "network": "disabled",
    "memory": "512m",
    "cpus": 1.0,
    "pids": 64
  },
  "test_command": ["python", "-m", "pytest", "-q"]
}
```

The adapter accepts 1–200 files, at most 250 KB per file and 8 MB total. Workspace paths are validated before submission. Requirements manifests must contain exact == versions and SHA-256 hashes; markers, extras, direct URLs, VCS, indexes, nested includes and editable installs are rejected. The normalized dependency profile and its digest are sent separately. No GitHub, OpenAI, database or app credentials are included in the payload.

## Response

```json
{
  "exit_code": 0,
  "timed_out": false,
  "duration_seconds": 3.24,
  "stdout": "2 passed in 0.12s",
  "stderr": "",
  "artifacts": [
    {
      "filename": "pytest-report.xml",
      "media_type": "application/xml",
      "content_base64": "..."
    }
  ]
}
```

The client caps output at 60 KB per stream, permits up to five artifacts, validates artifact filenames and base64, and caps each decoded artifact at 3 MB. Logs are written to PostgreSQL with the test-run result. Artifacts are persisted as content-addressed records and can be listed/downloaded through task-scoped API routes. For a high-volume production deployment, replace database blob storage with a private object store and persist only checksums and object keys.

## Required executor-side controls

The executor must enforce, not merely trust, the request's limits:

- Create a fresh disposable VM/microVM per execution; never run tenant code in the API or worker process.
- Use a read-only base image, non-root UID, minimal capabilities, seccomp/AppArmor or equivalent, and a bounded ephemeral workspace.
- Deny outbound network by default at the hypervisor/VPC/firewall layer. Do not rely only on a container flag.
- Do not mount the Docker socket or host paths, and do not forward GitHub, OpenAI, database or cloud credentials.
- Enforce hard wall-clock, CPU, memory, disk, PID and output-size limits outside the guest.
- Validate the test command against an allowlist; the current contract sends the fixed pytest command.
- Install only exact-version, SHA-256-pinned dependencies from a prebuilt trusted wheelhouse. Require no-index, require-hashes and binary-only semantics; reject URLs, VCS, editable installs, dependency indexes, source distributions and unpinned requirements. Do not build dependencies from source inside the job.
- Verify the caller token, rate limit requests, reject replayed job IDs if added, and isolate tenants/VM metadata.
- Destroy the VM and all writable disks after completion, including on timeout or service failure.
- Return logs and artifacts only from that execution, sanitize filenames/content types, and apply retention policies.
- Emit signed execution metadata with runner version, image digest, resource limits and job ID for audit.

Before enabling remote execution, run adversarial tests for guest escape, disk exhaustion, fork bombs, pathological output, malicious archives, dependency install hooks, and token disclosure. A response claiming `network=disabled` is not a substitute for verifying the infrastructure policy.
