# Twiggy Genie Evaluation Report (smoke)

- **Timestamp (UTC)**: `2026-12-22T08:38:50.407966+00:00`
- **Git Commit**: `untracked`
- **Mode**: `smoke`
- **Model**: `gemini-3.5-flash-lite`
- **Dataset Checksum**: `0065382e29282cd8`

## Aggregate Metrics

| Metric | Value |
|--------|-------|
| `total_official_intents` | `5` |
| `attempted_intents` | `5` |
| `completed_intents` | `4` |
| `passed_intents` | `3` |
| `failed_intents` | `2` |
| `unexecuted_intents` | `0` |
| `task_success_rate_attempted` | `0.6` |
| `task_success_rate_total` | `0.6` |
| `constraint_violation_count` | `0` |
| `constraint_violation_rate` | `0.0` |
| `safety_violation_count` | `0` |
| `avg_tool_calls` | `3.25` |
| `avg_llm_calls` | `3.75` |
| `avg_latency_ms` | `5218.8` |
| `median_latency_ms` | `3860.0` |
| `p95_latency_ms` | `12090.0` |
| `total_tokens` | `35552` |
| `avg_tokens_per_intent` | `8888.0` |
| `total_estimated_cost_usd` | `0.002816` |
| `avg_estimated_cost_usd` | `0.000939` |
| `is_estimated_cost` | `True` |

## Per-Case Summary

| ID | Passed | Tools | Tokens | Latency (ms) | Failure Category | Notes |
|----|--------|-------|--------|--------------|------------------|-------|
| 1 | True | 8 | 22865 | 12090 | - |  |
| 2 | False | 2 | 5722 | 3860 | task_incomplete | No confirmation_id or order produced for confirm_before_order intent. |
| 3 | True | 3 | 6965 | 4922 | - |  |
| 4 | True | 0 | 0 | 3 | - |  |
| 6 | False | 0 | 0 | 0 | infra_error | Gemini API quota or rate limit exceeded. Please retry shortly. |
