"""Small pure-Python evaluation helpers for benchmark result aggregation."""
from collections.abc import Iterable
from statistics import mean


def rate(successes: int, total: int) -> float:
    if total < 0 or successes < 0 or successes > total:
        raise ValueError("Expected 0 <= successes <= total")
    return successes / total if total else 0.0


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
