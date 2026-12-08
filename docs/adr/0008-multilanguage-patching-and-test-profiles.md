# ADR 0008: multi-language patch validation and fixed sandbox profiles

- **Status:** Accepted
- **Date:** 2026-12-08
- **Context:** Phase 7 indexed Python, Java, JavaScript, TypeScript and Ruby and exposed symbol relationships, but the coding path was still limited to Python patch targets and pytest-only execution. Returning non-Python chunks as context without safe write/test support left those repositories only partially supported.
- **Decision:** Permit patch targets only for the existing indexed-language allowlist. Validate Python with AST and other languages with Tree-sitter syntax-error nodes. Build the test workspace from a pinned commit, retrieved file allowlist and a small non-executable manifest/config allowlist. Select test profile IDs deterministically from the workspace and map each ID to a static argument list inside the sandbox. The LLM never controls a command or shell fragment.
- **Rationale:** Parser reuse reduces language-specific policy drift. Fixed profile IDs separate project intent from command execution and allow local/remote runners to implement the same contract. Re-fetching the approved source at execution time preserves provenance.
- **Alternatives considered:**
  - **Python-only patches:** safer but did not complete the supported-language scope advertised by the repository indexer.
  - **LLM-generated shell commands:** flexible but expands the model authority and complicates command validation.
  - **Arbitrary manifest-driven package installation:** convenient but permits untrusted install hooks and uncontrolled network resolution.
- **Consequences:**
  - Supported source extensions are Python, Java, JavaScript, TypeScript/TSX and Ruby; all others remain read-only/context-excluded.
  - The local sandbox image contains language runtimes but does not install untrusted project dependencies at runtime.
  - Python remote requirements must be exact-version and SHA-256 pinned. Other language package caches and lockfile attestation must be built and operated by the external runner.
  - The remote VM/microVM service remains external. Its isolation, egress restrictions, caches and adversarial testing are deployment responsibilities.
  - Retrieval and generation benchmark datasets and multilingual regression scoring are still required.
- **Safety invariants:** Every patch is restricted to complete retrieved source files, syntax-validated, reconstructed against the approved commit and subject to explicit human approval before sandbox execution. PR publication remains a separate action after passing tests.
