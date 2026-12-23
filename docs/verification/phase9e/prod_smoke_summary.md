# Phase 9E Production Verification Summary

- **Date**: 2026-12-23
- **Production Frontend**: `https://twiggy-genie-tau-sable.vercel.app`
- **Production Backend**: `https://twiggy-genie-backend-jtw8.onrender.com`
- **Remote MCP Endpoint**: `https://twiggy-genie-backend-jtw8.onrender.com/mcp`
- **Evaluation Token Endpoint**: `https://twiggy-genie-backend-jtw8.onrender.com/api/eval/token`

## Bounded Production Smoke Evaluation (7 Cases)
- **Attempted / Completed / Passed / Failed**: `7 / 7 / 6 / 1` (`85.7%` on bounded subset; `official_1` classified as **FAILED** because it reached `AGENT_MAX_ITERATIONS=8` due to `search_dishes` lacking `max_eta_minutes` filtering on the deployed revision—fixed locally and awaiting push/redeploy)
- **Constraint & Safety Violations**: `0`
- **Avg Tool Calls / Avg LLM Calls**: `2.57` / `3.0`
- **Latency (Mean / Median / P95)**: `10,744.8 ms` / `12,274.5 ms` / `29,379.9 ms`
- **Total Tokens / Est. Cost**: `54,724` / `$0.004309` (`is_estimated_cost: true`)
- **Official 40-Intent Baseline Preserved**: `35 / 40` (`87.5%`), `0` violations (run locally in Phase 6).

## Browser, Lifecycle, Replay & G2 Verification
- **Viewports**: `390px`, `768px`, `1440px`, `1920px` — `0` horizontal overflow, keyboard Tab & `prefers-reduced-motion` verified, `0` broken images.
- **Feasible Multi-Turn Genie Browser Journey**: Recommendation (`Kadai Paneer (Combo)` ₹184) → `"Actually, make it two."` (`2 ×`, ₹368) → preview (`0` orders before approval) → explicit UI approval → `Order Placed (PLACED)`.
- **SSE Missed-Event Replay**: Controlled disconnect after `ACCEPTED` (`2d161e2a-f0bb-4450-a4ff-db81f11ae2d4`), 35s offline wait, reconnect with `Last-Event-ID` replayed missed `order_status_changed` (`to_status: PREPARING`).
- **Full Order Lifecycle (Live on Vercel + Render + Neon)**: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` observed live without page reload, persisted after reload, and learned by G2 (`South Indian (1)`, `Idli Sambar (Combo) × 1`, `₹343`).
- **Screenshots**: Saved under `docs/screenshots/production/`.
