# Phase 4 — Final Integration & G4 Verification

- Branch: `refactor/deterministic-rag-pipeline`
- Base commit: `a371103`
- Dataset: `ai-service/tests/eval/golden_dataset.jsonl` (80 cases)
- Machine report: `docs/benchmarks/phase4_pipeline_report.json`
- Regression baseline: `docs/benchmarks/phase4_pipeline_baseline.json`

## Verification

| Check | Result |
| :--- | :--- |
| Unit + integration + contract tests | `451 passed, 0 skipped` |
| Black / isort / flake8 | pass |
| `docker compose build ai-service` | pass |
| Container import smoke test | pass |
| Docker Python 3.12 unit + contract tests | 359 passed |
| Protected files staged/committed | no |

## Benchmark (real Postgres + real embeddings)

| Metric | Result |
| :--- | :--- |
| Intent accuracy | 85.00% |
| Model accuracy | 93.75% |
| Error-code accuracy | 100.00% |
| Recall@5 | 90.91% |
| MRR@5 | 84.85% |
| nDCG@5 | 86.44% |
| False-sufficient on fake error codes | 0.00% (0/10) |
| Brand cross-contamination | 0.00% |
| Retrieval error rate | 0.00% |

## G4 KPI

| KPI | Target | Result |
| :--- | :--- | :--- |
| Template TTFT | < 100 ms | 8.9–27.9 ms |
| Happy-path TTFT | < 2.5 s | 31–79 ms |
| Internal template render | < 50 ms | ~0.001–0.002 ms |
| Brand cross-contamination | 0% | 0% |
| False-sufficient on fake error codes | 0% | 0% |

## RRF grid search

Grid: `rrf_fts_weight ∈ {0.6, 0.8, 1.0, 1.2}` × `rrf_k ∈ {30, 45, 60}`.

All 12 configurations produced identical aggregate metrics on this 80-case set.
The script therefore retained the specification default (`0.8 / 60`) instead of
changing configuration on a tie. Regression lock against the baseline passed.

## Live validation note

The configured `OTHER_MODEL=gpt-5.4-mini-2026-03-17` is not available upstream
(`model_not_found`). With a temporary `OTHER_MODEL=gpt-4o-mini` override:

- `/api/v1/chat` returned `200`, model `gpt-4o-mini-2024-07-18`, 645-char answer,
  1 citation, 9.47 s.
- `/api/v1/chat/stream` returned `200`, 222 token events, metadata events,
  `timing`, and `done`.
- The upstream provider was rate-limited/slow during the live run, so live TTFT
  is not representative. Deterministic pipeline TTFT is measured above with a
  fake streaming model.

Action for deployment: update `.env` to an available model and review
`LLM_TIMEOUT` for the selected provider.
