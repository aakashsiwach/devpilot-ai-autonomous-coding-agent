"""GitHub write adapter contract. Production should use short-lived GitHub App tokens."""
from dataclasses import dataclass

@dataclass
class PullRequestDraft:
    title: str
    body: str
    branch: str
    base_branch: str

class GitHubService:
    def create_branch_and_pr(self, repository: str, patch: str, draft: PullRequestDraft) -> str:
        raise NotImplementedError(
            "GitHub writes are disabled until App auth, repository authorization, "
            "patch validation and explicit human approval are implemented."
        )
