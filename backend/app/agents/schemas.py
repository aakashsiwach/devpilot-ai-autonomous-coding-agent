"""Typed, constrained model outputs for the coding workflow."""
from pydantic import BaseModel, Field


class PlanOutput(BaseModel):
    objective: str = Field(description="One-sentence restatement of the requested change")
    steps: list[str] = Field(min_length=3, max_length=8)
    likely_files: list[str] = Field(default_factory=list, max_length=8)
    assumptions: list[str] = Field(default_factory=list, max_length=6)


class FileChange(BaseModel):
    path: str = Field(min_length=1, max_length=300)
    updated_content: str = Field(min_length=1, max_length=250_000)
    explanation: str = Field(min_length=1, max_length=1000)


class PatchOutput(BaseModel):
    changes: list[FileChange] = Field(min_length=1, max_length=3)
    summary: str = Field(min_length=1, max_length=1500)


class ReviewFinding(BaseModel):
    severity: str
    path: str | None = None
    finding: str


class ReviewOutput(BaseModel):
    approved: bool
    findings: list[ReviewFinding] = Field(default_factory=list, max_length=12)
    summary: str = Field(min_length=1, max_length=2000)
    revision_instructions: str = Field(default="", max_length=4000)
