# Retrieval evaluation

DevPilot includes a small labeled retrieval smoke benchmark and a reusable evaluator. It reports:
- hit-rate@k
- precision@k
- Recall@k
- mean reciprocal rank (MRR)
- normalized discounted cumulative gain (nDCG@k)

Results are aggregated overall and by query language. The evaluator keeps per-query rankings and metric values in the JSON report so a regression can be investigated without rerunning the model.

## Included labeled dataset

The initial JSONL dataset covers Python, Java, JavaScript, TypeScript and Ruby. Java/JavaScript/TypeScript/Ruby cases target the small multi-language fixture corpus in `backend/eval/fixtures/multilanguage_repo/`. Python cases target real DevPilot source files.

These are smoke/evaluation fixtures, not a representative industry benchmark. A meaningful quality baseline must be generated against a repository that has been indexed at the intended commit, then expanded with manually reviewed queries and relevance judgments from the target codebase.

## Live evaluation

From the backend directory, after indexing the DevPilot repository (including the evaluation fixtures) and configuring the embedding provider:

    python -m app.rag.evaluate --dataset eval/retrieval_cases.jsonl --repository-id <INDEXED_REPOSITORY_UUID> --top-k 8 --candidate-limit 40 --output eval/reports/devpilot-retrieval.json

The live mode uses the same dense + lexical RRF + lexical reranking + symbol-graph retrieval service as the application. It saves each case's retrieved path ranking and its metrics.

## Offline regression scoring

A saved report contains `rankings_by_case`. Score those same rankings against an updated label set without touching the database or embedding API:

    python -m app.rag.evaluate --dataset eval/retrieval_cases.jsonl --rankings-input eval/reports/devpilot-retrieval.json --top-k 8 --output eval/reports/offline-rescore.json

For a retriever change, run live evaluation against the same pinned repository commit and compare the JSON outputs. Keep the old output as the baseline and review any language-level recall, MRR or nDCG regression before changing ranking weights.

## Metric definitions

- Hit-rate@k: fraction of queries with at least one relevant path in the first k unique paths.
- Precision@k: relevant unique paths in the first k divided by k.
- Recall@k: relevant unique paths in the first k divided by all labeled relevant paths for the query.
- MRR: mean reciprocal rank of the first relevant path.
- nDCG@k: binary-relevance discounted gain normalized by the ideal ordering.

An empty ranking is scored as zero. Duplicate paths in a ranking are deduplicated before computing ranks. Cases with missing rankings are retained and count as zero, so partial benchmark runs cannot silently inflate the score.
