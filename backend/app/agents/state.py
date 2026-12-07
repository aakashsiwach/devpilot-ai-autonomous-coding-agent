from typing import TypedDict


class CodingState(TypedDict, total=False):
    task: str
    plan: list[str]
    retrieved_context: list[str]
    diff: str
    review: str
    approved: bool
    errors: list[str]
