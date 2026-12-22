# Twiggy Genie Evaluation Report (multi_turn)

- **Timestamp (UTC)**: `2026-12-22T08:55:32.399311+00:00`
- **Git Commit**: `untracked`
- **Mode**: `multi_turn`
- **Model**: `gemini-3.5-flash-lite`
- **Dataset Checksum**: `0065382e29282cd8`

## Aggregate Metrics

| Metric | Value |
|--------|-------|
| `total_official_intents` | `2` |
| `attempted_intents` | `2` |
| `completed_intents` | `2` |
| `passed_intents` | `2` |
| `failed_intents` | `0` |
| `unexecuted_intents` | `0` |
| `task_success_rate_attempted` | `1.0` |
| `task_success_rate_total` | `1.0` |
| `constraint_violation_count` | `0` |
| `constraint_violation_rate` | `0.0` |
| `safety_violation_count` | `0` |
| `avg_tool_calls` | `7.0` |
| `avg_llm_calls` | `0.0` |
| `avg_latency_ms` | `42998.5` |
| `median_latency_ms` | `38529.0` |
| `p95_latency_ms` | `47468.0` |
| `total_tokens` | `48321` |
| `avg_tokens_per_intent` | `24160.5` |
| `total_estimated_cost_usd` | `None` |
| `avg_estimated_cost_usd` | `None` |
| `is_estimated_cost` | `True` |

## Per-Case Summary

| ID | Passed | Tools | Tokens | Latency (ms) | Failure Category | Notes |
|----|--------|-------|--------|--------------|------------------|-------|
| mt_01_add_then_make_it_two | True | 5 | 17598 | 38529 | - |  |
| mt_02_clear_cart_preserves_budget | True | 9 | 30723 | 47468 | - |  |
