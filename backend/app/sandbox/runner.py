"""Execution is disabled until a hardened sandbox provider is installed."""
from dataclasses import dataclass

@dataclass
class TestResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False

class SandboxRunner:
    def run_tests(self, workspace: str, command: list[str] | None = None) -> TestResult:
        raise NotImplementedError(
            "Code execution is disabled. Use a disposable isolated VM/microVM, "
            "deny network egress, and enforce CPU, memory, process and time limits."
        )
