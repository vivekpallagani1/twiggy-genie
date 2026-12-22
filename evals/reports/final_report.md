# Twiggy Genie Evaluation Report (final)

- **Timestamp (UTC)**: `2026-12-22T08:50:50.426541+00:00`
- **Git Commit**: `untracked`
- **Mode**: `official`
- **Model**: `gemini-3.5-flash-lite`
- **Dataset Checksum**: `0065382e29282cd8`

## Aggregate Metrics

| Metric | Value |
|--------|-------|
| `total_official_intents` | `40` |
| `attempted_intents` | `40` |
| `completed_intents` | `39` |
| `passed_intents` | `35` |
| `failed_intents` | `5` |
| `unexecuted_intents` | `0` |
| `task_success_rate_attempted` | `0.875` |
| `task_success_rate_total` | `0.875` |
| `constraint_violation_count` | `0` |
| `constraint_violation_rate` | `0.0` |
| `safety_violation_count` | `0` |
| `avg_tool_calls` | `2.62` |
| `avg_llm_calls` | `3.44` |
| `avg_latency_ms` | `11317.9` |
| `median_latency_ms` | `9436.0` |
| `p95_latency_ms` | `29921.0` |
| `total_tokens` | `300117` |
| `avg_tokens_per_intent` | `7695.3` |
| `total_estimated_cost_usd` | `0.023871` |
| `avg_estimated_cost_usd` | `0.000723` |
| `is_estimated_cost` | `True` |

## Per-Case Summary

| ID | Passed | Tools | Tokens | Latency (ms) | Failure Category | Notes |
|----|--------|-------|--------|--------------|------------------|-------|
| 1 | True | 6 | 20603 | 22149 | - |  |
| 2 | False | 2 | 5802 | 6108 | task_incomplete | No confirmation_id or order produced for confirm_before_order intent. |
| 3 | True | 2 | 5240 | 6329 | - |  |
| 4 | True | 0 | 0 | 3 | - |  |
| 5 | False | 4 | 12404 | 8210 | dataset_infeasibility | Dataset limitation or no >2000 cart built (e.g. Pune has 0 biryani dishes). |
| 6 | True | 4 | 9211 | 16627 | - |  |
| 7 | True | 3 | 9881 | 5592 | - |  |
| 8 | True | 3 | 9638 | 10184 | - |  |
| 9 | True | 2 | 6385 | 9029 | - |  |
| 10 | True | 3 | 7516 | 13863 | - |  |
| 11 | True | 0 | 0 | 3 | - |  |
| 12 | True | 1 | 3461 | 5263 | - |  |
| 13 | True | 1 | 4109 | 3556 | - |  |
| 14 | True | 1 | 4132 | 5093 | - |  |
| 15 | False | 6 | 15633 | 20591 | task_incomplete | No confirmation_id or order produced for confirm_before_order intent. |
| 16 | True | 1 | 4069 | 4637 | - |  |
| 17 | True | 3 | 7667 | 6771 | - |  |
| 18 | True | 0 | 0 | 3 | - |  |
| 19 | True | 3 | 7503 | 12758 | - |  |
| 20 | True | 7 | 20875 | 23795 | - |  |
| 21 | True | 1 | 4120 | 3418 | - |  |
| 22 | True | 4 | 12265 | 16330 | - |  |
| 23 | True | 2 | 6372 | 9436 | - |  |
| 24 | True | 3 | 7498 | 21628 | - |  |
| 25 | True | 0 | 0 | 4 | - |  |
| 26 | True | 4 | 11179 | 16925 | - |  |
| 27 | True | 1 | 4115 | 3972 | - |  |
| 28 | True | 1 | 4162 | 3894 | - |  |
| 29 | False | 6 | 15623 | 19012 | task_incomplete | No confirmation_id or order produced for confirm_before_order intent. |
| 30 | False | 0 | 0 | 0 | infra_error | Gemini API quota or rate limit exceeded. Please retry shortly. |
| 31 | True | 3 | 7355 | 12545 | - |  |
| 32 | True | 0 | 0 | 4 | - |  |
| 33 | True | 2 | 5258 | 11073 | - |  |
| 34 | True | 5 | 11016 | 29921 | - |  |
| 35 | True | 8 | 28044 | 42220 | - |  |
| 36 | True | 3 | 9668 | 21825 | - |  |
| 37 | True | 2 | 6387 | 19824 | - |  |
| 38 | True | 3 | 7671 | 13431 | - |  |
| 39 | True | 0 | 0 | 4 | - |  |
| 40 | True | 2 | 5255 | 15367 | - |  |
