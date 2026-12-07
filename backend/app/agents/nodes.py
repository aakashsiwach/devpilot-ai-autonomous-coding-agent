from app.agents.state import CodingState


def plan_task(state: CodingState) -> CodingState:
    task = state.get("task", "")
    return {"plan": [
        "Inspect the affected module and its callers",
        "Retrieve relevant symbols, tests and configuration",
        f"Implement a minimal change for: {task}",
        "Add or update targeted tests",
        "Review the patch and validate it in an isolated environment",
    ]}


def retrieve_context(state: CodingState) -> CodingState:
    # Replace with repository-scoped hybrid retrieval (lexical + vector + symbol graph).
    return {"retrieved_context": []}


def draft_patch(state: CodingState) -> CodingState:
    # Never fabricate a diff when no repository context has been loaded.
    return {"diff": "", "errors": ["Code generation adapter is not configured with repository context."]}


def review_patch(state: CodingState) -> CodingState:
    return {"review": "No patch generated. Configure repository retrieval and the model adapter before review."}
