"""Evaluation helpers for task and retrieval metrics."""
from collections.abc import Iterable, Sequence
from statistics import mean


def rate(successes: int, total: int) -> float:
    if total < 0 or successes < 0 or successes > total:
        raise ValueError("Expected 0 <= successes <= total")
    return successes / total if total else 0.0


def precision_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    selected = list(retrieved[:k])
    return sum(item in relevant for item in selected) / k


def recall_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    if not relevant:
        return 0.0
    return sum(item in relevant for item in retrieved[:k]) / len(relevant)


def reciprocal_rank(retrieved: Sequence[str], relevant: set[str]) -> float:
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    dcg = sum(
        (1.0 / __import__("math").log2(rank + 1))
        for rank, item in enumerate(retrieved[:k], start=1)
        if item in relevant
    )
    ideal_hits = min(len(relevant), k)
    ideal = sum(1.0 / __import__("math").log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / ideal if ideal else 0.0


def summarize_runs(runs: Iterable[dict]) -> dict[str, float | int]:
    records = list(runs)
    total = len(records)
    completed = sum(bool(row.get("completed")) for row in records)
    tests_passed = sum(bool(row.get("tests_passed")) for row in records)
    accepted = sum(bool(row.get("reviewer_accepted")) for row in records)
    latencies = [float(row["latency_seconds"]) for row in records if row.get("latency_seconds") is not None]
    costs = [float(row["cost_usd"]) for row in records if row.get("cost_usd") is not None]
    return {
        "total_runs": total,
        "completion_rate": rate(completed, total),
        "test_pass_rate": rate(tests_passed, total),
        "review_acceptance_rate": rate(accepted, total),
        "mean_latency_seconds": mean(latencies) if latencies else 0.0,
        "mean_cost_usd": mean(costs) if costs else 0.0,
    }
