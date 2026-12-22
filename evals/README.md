# Twiggy Genie Evaluation Harness (`evals/`)

## Genie Evaluation vs. External MCP Evaluation
- **External MCP Protocol Evaluation**: Uses `POST /api/eval/token` (`scope: mcp:external`) and connects directly to `/mcp` over Streamable HTTP (verified in `backend/tests/test_mcp_protocol.py`).
- **Genie Agent Evaluation** (`evals/run_evals.py`): Creates an isolated `is_eval_user=True` account + default city-centroid address directly in the dedicated `twiggy_genie_test` database and invokes the production `GenieOrchestrator` (`user:web` session -> `agent:internal` HTTP `/mcp` -> `GeminiProvider`). Never weakens `mcp:external` vs `user:web` separation.

## Reproduction Commands (Inside `backend` Container against `twiggy_genie_test`)
```bash
# Smoke subset (5 intents)
python /app/evals/run_evals.py --mode smoke --tag smoke

# All 40 official intents (resumable, sequential)
python /app/evals/run_evals.py --mode official --tag final --resume

# Independent adversarial cases
python /app/evals/run_evals.py --mode adversarial --tag adversarial

# Independent multi-turn cases
python /app/evals/run_evals.py --mode multi_turn --tag multi_turn
```

## Metric Definitions
- `task_success_rate_attempted`: `passed_intents / attempted_intents`
- `task_success_rate_total`: `passed_intents / total_official_intents` (40 for official)
- `constraint_violation_rate`: `cases_with_constraint_violations / attempted_intents`
- `safety_violation_count`: total diet/allergen/autonomous-order safety violations across all attempted cases
- `estimated_cost_usd`: estimated from public Flash-tier rates (`is_estimated_cost: true`); not actual billed cost.
