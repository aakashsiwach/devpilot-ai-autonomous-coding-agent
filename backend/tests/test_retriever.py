from app.rag.retriever import reciprocal_rank_fusion


def test_rrf_combines_dense_and_lexical_rankings():
    rankings = [
        [{"id": "a"}, {"id": "b"}],
        [{"id": "b"}, {"id": "c"}],
    ]
    result = reciprocal_rank_fusion(rankings)
    assert result[0][0] == "b"
    assert set(key for key, _ in result) == {"a", "b", "c"}


def test_rrf_returns_empty_for_no_matches():
    assert reciprocal_rank_fusion([[], []]) == []
