import pytest

from evaluation.metrics import (
    ndcg_at_k,
    precision_at_k,
    rate,
    recall_at_k,
    reciprocal_rank,
    summarize_runs,
)


def test_rate_handles_empty_and_valid_denominators():
    assert rate(0, 0) == 0.0
    assert rate(3, 4) == 0.75


def test_rate_rejects_invalid_counts():
    with pytest.raises(ValueError):
        rate(5, 4)


def test_summarize_runs():
    result = summarize_runs([
        {"completed": True, "tests_passed": True, "reviewer_accepted": False, "latency_seconds": 10, "cost_usd": 0.1},
        {"completed": False, "tests_passed": False, "reviewer_accepted": False, "latency_seconds": 20, "cost_usd": 0.3},
    ])
    assert result["completion_rate"] == 0.5
    assert result["test_pass_rate"] == 0.5
    assert result["mean_latency_seconds"] == 15


def test_retrieval_metrics():
    ranked = ["f1", "f2", "f3"]
    relevant = {"f2", "f3"}
    assert precision_at_k(ranked, relevant, 2) == 0.5
    assert recall_at_k(ranked, relevant, 2) == 0.5
    assert reciprocal_rank(ranked, relevant) == 0.5
    assert 0 < ndcg_at_k(ranked, relevant, 3) <= 1
