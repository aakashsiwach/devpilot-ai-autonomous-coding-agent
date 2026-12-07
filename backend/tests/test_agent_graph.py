from app.agents.graph import run_task_graph


def test_coding_graph_refuses_to_run_without_indexed_commit():
    result = run_task_graph(
        task="Fix an authentication bug",
        repository_id="00000000-0000-0000-0000-000000000000",
        clone_url="https://github.com/example/project",
        branch="main",
        indexed_commit_sha="",
    )
    assert result["diff"] == ""
    assert result["review_approved"] is False
    assert any("indexed commit" in error for error in result["errors"])
