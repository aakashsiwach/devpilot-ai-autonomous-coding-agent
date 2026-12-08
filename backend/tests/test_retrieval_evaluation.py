import json

import pytest

from app.rag.evaluate import (
    evaluate_rankings,
    load_cases,
    load_rankings,
    score_ranking,
)


def test_ranking_metrics_calculate_hit_rate_recall_mrr_precision_and_ndcg():
    metrics = score_ranking(
        relevant_paths=["src/target.py"],
        ranked_paths=["src/noise.py", "src/target.py", "src/other.py"],
        k=3,
    )

    assert metrics["hit_rate@3"] == 1.0
    assert metrics["precision@3"] == pytest.approx(1 / 3)
    assert metrics["recall@3"] == 1.0
    assert metrics["reciprocal_rank"] == 0.5
    assert metrics["ndcg@3"] == pytest.approx(1 / 1.5849625007)


def test_ranking_metrics_return_zero_when_no_relevant_document_is_retrieved():
    metrics = score_ranking(
        relevant_paths=["src/target.py"],
        ranked_paths=["src/noise.py", "src/other.py"],
        k=5,
    )

    assert metrics["hit_rate@5"] == 0.0
    assert metrics["precision@5"] == 0.0
    assert metrics["recall@5"] == 0.0
    assert metrics["reciprocal_rank"] == 0.0
    assert metrics["ndcg@5"] == 0.0


def test_ranking_metrics_deduplicate_retrieved_paths():
    metrics = score_ranking(
        relevant_paths=["src/target.py"],
        ranked_paths=["src/target.py", "src/target.py", "src/noise.py"],
        k=3,
    )
    assert metrics["precision@3"] == pytest.approx(1 / 3)
    assert metrics["reciprocal_rank"] == 1.0


def test_evaluation_report_groups_metrics_by_language():
    cases = [
        {
            "id": "python-case",
            "language": "python",
            "query": "python query",
            "relevant_paths": ["src/target.py"],
        },
        {
            "id": "java-case",
            "language": "java",
            "query": "java query",
            "relevant_paths": ["src/Target.java"],
        },
        {
            "id": "second-python-case",
            "language": "python",
            "query": "another python query",
            "relevant_paths": ["src/another.py"],
        },
    ]
    report = evaluate_rankings(
        cases,
        {
            "python-case": ["src/target.py"],
            "java-case": ["src/noise.java", "src/Target.java"],
            "second-python-case": [],
        },
        k=2,
        metadata={"mode": "offline"},
    )

    assert report["dataset"]["cases"] == 3
    assert report["overall"]["query_count"] == 3
    assert report["by_language"]["python"]["query_count"] == 2
    assert report["by_language"]["python"]["hit_rate@2"] == 0.5
    assert report["by_language"]["java"]["mrr"] == 0.5
    assert report["metadata"]["mode"] == "offline"


def test_load_cases_rejects_duplicate_ids_and_unknown_languages(tmp_path):
    duplicate = tmp_path / "duplicate.jsonl"
    duplicate.write_text(
        '{"id":"same","language":"python","query":"first","relevant_paths":["a.py"]}'
        + chr(10)
        + '{"id":"same","language":"python","query":"second","relevant_paths":["b.py"]}'
        + chr(10),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(duplicate)

    unknown = tmp_path / "unknown.jsonl"
    unknown.write_text(
        '{"id":"x","language":"go","query":"query","relevant_paths":["a.go"]}'
        + chr(10),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported language"):
        load_cases(unknown)

def test_offline_ranking_file_can_be_scored_without_live_search(tmp_path):
    dataset = tmp_path / "cases.jsonl"
    dataset.write_text(
        '{"id":"case-a","language":"typescript","query":"query","relevant_paths":["src/a.ts"]}'
        + chr(10),
        encoding="utf-8",
    )
    rankings = tmp_path / "rankings.json"
    rankings.write_text(
        json.dumps({"rankings_by_case": {"case-a": ["src/a.ts", "src/noise.ts"]}}),
        encoding="utf-8",
    )

    cases = load_cases(dataset)
    loaded_rankings = load_rankings(rankings)
    report = evaluate_rankings(cases, loaded_rankings, k=2)

    assert report["overall"]["recall@2"] == 1.0
    assert report["by_language"]["typescript"]["ndcg@2"] == 1.0

def test_evaluation_rejects_rankings_for_unknown_case_ids():
    cases = [{
        "id": "known",
        "language": "python",
        "query": "query",
        "relevant_paths": ["a.py"],
    }]
    with pytest.raises(ValueError, match="unknown case"):
        evaluate_rankings(cases, {"not-known": ["a.py"]}, k=2)
