"""Labeled retrieval evaluation and offline ranking-score reports.

Live mode calls the repository retriever and embedding provider. Offline mode scores a saved
ranking JSON file without a database or model/provider call.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SUPPORTED_LANGUAGES = {"python", "java", "javascript", "typescript", "ruby"}
DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "eval" / "retrieval_cases.jsonl"


def load_cases(dataset_path: str | Path) -> list[dict[str, Any]]:
    path = Path(dataset_path)
    cases: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            try:
                case = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_number}") from exc
            case_id = str(case.get("id", "")).strip()
            language = str(case.get("language", "")).strip().lower()
            query = str(case.get("query", "")).strip()
            relevant = case.get("relevant_paths")
            if not case_id or case_id in seen_ids:
                raise ValueError(f"Missing or duplicate evaluation case ID at {path}:{line_number}")
            if language not in SUPPORTED_LANGUAGES:
                raise ValueError(f"Unsupported language in evaluation case {case_id}: {language}")
            if not query:
                raise ValueError(f"Evaluation query is empty: {case_id}")
            if (
                not isinstance(relevant, list)
                or not relevant
                or any(not isinstance(item, str) or not item.strip() for item in relevant)
            ):
                raise ValueError(f"Evaluation case {case_id} requires relevant_paths")
            normalized = sorted(set(item.strip() for item in relevant))
            if len(normalized) != len(relevant):
                raise ValueError(f"Evaluation case {case_id} contains duplicate relevant paths")
            seen_ids.add(case_id)
            cases.append({
                "id": case_id,
                "language": language,
                "query": query,
                "relevant_paths": normalized,
            })
    if not cases:
        raise ValueError(f"Evaluation dataset is empty: {path}")
    return cases


def _unique_paths(paths: list[str]) -> list[str]:
    seen: set[str] = set()
    output = []
    for path in paths:
        if path not in seen:
            output.append(path)
            seen.add(path)
    return output


def score_ranking(relevant_paths: list[str], ranked_paths: list[str], k: int) -> dict[str, float]:
    if k < 1:
        raise ValueError("k must be at least 1")
    relevant = set(relevant_paths)
    ranked = _unique_paths(ranked_paths)[:k]
    hits = sum(1 for path in ranked if path in relevant)
    first_relevant_rank = next(
        (rank for rank, path in enumerate(ranked, start=1) if path in relevant),
        None,
    )

    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, path in enumerate(ranked, start=1)
        if path in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))

    return {
        f"hit_rate@{k}": 1.0 if hits else 0.0,
        f"precision@{k}": hits / k,
        f"recall@{k}": hits / len(relevant),
        "reciprocal_rank": 1.0 / first_relevant_rank if first_relevant_rank else 0.0,
        f"ndcg@{k}": dcg / idcg if idcg else 0.0,
    }


def _mean_metrics(rows: list[dict[str, float]], k: int) -> dict[str, float]:
    metric_names = [
        f"hit_rate@{k}",
        f"precision@{k}",
        f"recall@{k}",
        "mrr",
        f"ndcg@{k}",
    ]
    if not rows:
        return {name: 0.0 for name in metric_names}
    return {
        name: round(
            sum(row["reciprocal_rank" if name == "mrr" else name] for row in rows) / len(rows),
            6,
        )
        for name in metric_names
    }


def evaluate_rankings(
    cases: list[dict[str, Any]],
    rankings_by_case: dict[str, list[str]],
    *,
    k: int = 8,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if k < 1:
        raise ValueError("k must be at least 1")
    unknown = set(rankings_by_case) - {case["id"] for case in cases}
    if unknown:
        raise ValueError(f"Rankings contain unknown case IDs: {', '.join(sorted(unknown))}")

    per_case = []
    by_language: dict[str, list[dict[str, float]]] = defaultdict(list)
    all_metrics: list[dict[str, float]] = []
    normalized_rankings: dict[str, list[str]] = {}
    for case in cases:
        ranking = rankings_by_case.get(case["id"], [])
        if not isinstance(ranking, list) or any(not isinstance(path, str) for path in ranking):
            raise ValueError(f"Invalid ranked path list for evaluation case {case['id']}")
        ranking = _unique_paths(ranking)
        normalized_rankings[case["id"]] = ranking
        metrics = score_ranking(case["relevant_paths"], ranking, k)
        by_language[case["language"]].append(metrics)
        all_metrics.append(metrics)
        per_case.append({
            **case,
            "ranked_paths": ranking[:k],
            "metrics": metrics,
        })

    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "top_k": k,
        "metadata": metadata or {},
        "dataset": {
            "cases": len(cases),
            "languages": sorted({case["language"] for case in cases}),
        },
        "overall": {
            "query_count": len(cases),
            **_mean_metrics(all_metrics, k),
        },
        "by_language": {
            language: {
                "query_count": len(rows),
                **_mean_metrics(rows, k),
            }
            for language, rows in sorted(by_language.items())
        },
        "rankings_by_case": normalized_rankings,
        "per_case": per_case,
    }


def run_live_evaluation(
    repository_id: str,
    cases: list[dict[str, Any]],
    *,
    k: int = 8,
    candidate_limit: int = 40,
) -> dict[str, Any]:
    # Import lazily: offline scoring must not need provider keys or database access.
    from app.rag.search import search_repository

    rankings: dict[str, list[str]] = {}
    for case in cases:
        results = search_repository(
            repository_id=repository_id,
            query=case["query"],
            limit=k,
            candidate_limit=candidate_limit,
        )
        rankings[case["id"]] = [str(item["path"]) for item in results]
    return evaluate_rankings(
        cases,
        rankings,
        k=k,
        metadata={
            "mode": "live",
            "repository_id": repository_id,
            "retriever": "dense+lexical RRF+lexical rerank+symbol-graph expansion",
            "candidate_limit": candidate_limit,
        },
    )


def load_rankings(path: str | Path) -> dict[str, list[str]]:
    with Path(path).open("r", encoding="utf-8") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict):
        raise ValueError("Ranking input must be a JSON object")
    rankings = payload.get("rankings_by_case", payload)
    if not isinstance(rankings, dict):
        raise ValueError("Ranking input must contain a rankings_by_case object")
    return rankings


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate repository code retrieval.")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="Labeled JSONL dataset")
    parser.add_argument("--repository-id", help="Indexed repository UUID for live retrieval")
    parser.add_argument("--rankings-input", help="Saved rankings JSON for offline scoring")
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--candidate-limit", type=int, default=40)
    parser.add_argument("--output", default="eval/reports/retrieval-report.json")
    args = parser.parse_args()

    cases = load_cases(args.dataset)
    if args.rankings_input:
        report = evaluate_rankings(
            cases,
            load_rankings(args.rankings_input),
            k=args.top_k,
            metadata={"mode": "offline", "rankings_input": str(args.rankings_input)},
        )
    else:
        if not args.repository_id:
            parser.error("Provide --repository-id for live evaluation or --rankings-input for offline scoring.")
        report = run_live_evaluation(args.repository_id, cases, k=args.top_k, candidate_limit=args.candidate_limit)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output_path),
        "dataset": report["dataset"],
        "overall": report["overall"],
        "by_language": report["by_language"],
    }, indent=2))


if __name__ == "__main__":
    main()
