# Evaluation

Use disposable repositories and fixed issue statements. Record task completion rate, patch apply rate, regression test pass rate, reviewer acceptance, retrieval precision@k, wall-clock latency, token usage/cost, and repair-loop success.

For Phase 2, add retrieval fixtures with expected relevant files/symbols. Measure Precision@k, Recall@k, MRR and nDCG separately for dense-only, lexical-only and RRF+reranker modes.

Do not report benchmark results until runs have been completed and artifacts retained. Include model name, prompt/version, embedding model, repository commit, environment and run date for reproducibility.
