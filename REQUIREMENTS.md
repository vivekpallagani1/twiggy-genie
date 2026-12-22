# REQUIREMENTS.md — Requirement Traceability & Dataset Analysis

> Primary source of truth: [requirements/PROBLEM_STATEMENT.md](requirements/PROBLEM_STATEMENT.md) and [data/README.md](data/README.md).

## 1. Official & Supplementary Competition Rules

| Source | Rule |
|--------|------|
| `requirements/PROBLEM_STATEMENT.md` | Core requirements M1–M6, G1–G3, Bonus, mandatory `/api/eval/token`, mandatory `/mcp` Streamable HTTP with 8 exact tool names, 15 hidden MCP tests, public GitHub repo created after brief unlocks |
| "How Round 2 works" screenshot *(supplementary official rule)* | Competition window: **Dec 21, 2026 12:00 AM IST → Dec 27, 2026 11:59 PM IST** (target readiness: **6:00 PM IST Dec 27**) |
| "How Round 2 works" screenshot *(supplementary official rule)* | Mandatory requirements receive marks **only if working on the live deployment** |
| "How Round 2 works" screenshot *(supplementary official rule)* | Final evaluation weighting: **50% project / 50% technical walkthrough** |

## 2. Project Grading Checklist (100 + 30 Bonus)

| Area | Weight | Primary Requirements |
|------|--------|---------------------|
| Auth and data model | 10 pts | M1 |
| Commerce API | 15 pts | M2 |
| MCP server | 20 pts | M3, `/api/eval/token` |
| Agent quality | 20 pts | M4 |
| Guardrails | 15 pts | M5 (+ 15 hidden MCP tests) |
| Evals | 10 pts | M6 |
| Engineering | 10 pts | Deployment, README, ARCHITECTURE, tests, code quality |
| Bonus | +30 pts | Voice, Hinglish, group orders, time/weather suggestions |

## 3. Mandatory Requirement Traceability Matrix

| ID | Requirement (Official Source) | Implementation Layer(s) | Verification / Acceptance Criteria |
|----|-------------------------------|------------------------|------------------------------------|
| **M1** | Auth & user profile: sign up, login, address, diet (`veg`/`jain`/`eggetarian`/`nonveg`), allergens, default budget; strict per-user isolation | `models/user.py`, `core/security.py`, `core/normalization.py`, `services/auth_service.py`, `services/profile_service.py`, `services/address_service.py`, `api/auth.py`, `api/profile.py`, `api/addresses.py` | **Implemented & Verified (Phase 2)**: Argon2id + PyJWT + rotating hashed refresh tokens with reuse detection; profile edits bump `profile_version`; in-place address edits bump `address.version`; cross-user access returns `404` |
| **M2** | Commerce API: search with cuisine, diet/veg, price, rating, ETA filters; menus; carts; preview/place/cancel/track; ETA = prep + distance; closed restaurants rejected; restart-safe lifecycle `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` | `services/catalogue_service.py`, `services/eta_service.py`, `services/pricing_service.py`, `services/cart_service.py`, `services/order_service.py`, `services/simulator_service.py`, `api/restaurants.py`, `api/cart.py`, `api/orders.py` | **Implemented & Verified (Phase 3)**: Seeded 120 restaurants & 3,000 dishes; Haversine ETA + multi-item prep; closed restaurants rejected; restart-safe simulator emits unique `order_events`; cancel allowed only in `PLACED`/`ACCEPTED` |
| **M3** | Remote MCP server: Official MCP Python SDK, Streamable HTTP at `/mcp`, per-user Bearer JWT auth, typed schemas, exact 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`), works in real MCP client | `mcp_server/server.py`, `mcp_server/auth.py` | **Implemented & Verified Locally (Phase 4)**: `mcp==2.4.0` Streamable HTTP at `/mcp`; unauthenticated returns `401`; verified via `mcp.client.streamable_http` & `@modelcontextprotocol/inspector --cli`; `place_order` requires valid `confirmation_id` + high-value challenge; `agent:internal` blocked (`AGENT_PLACEMENT_FORBIDDEN`) *(Public HTTPS deploy pending)* |
| **M3-EVAL** | `POST /api/eval/token` accepts `{diet, allergens, city, budget?}`, creates fresh isolated user + default city address, returns `{"token": "..."}` valid on `/mcp` | `api/eval.py`, `services/auth_service.py` | **Implemented & Verified (Phase 2)**: Supports all 4 diets; sequential calls yield strictly isolated users/addresses; token carries `mcp:external` scope and is blocked from `/api/profile`, `/api/addresses`, `/api/auth/me` |
| **M4** | Genie AI agent: NL ordering via same `/mcp` tools over HTTP; multi-turn (`"make it two"`, `"swap paneer for something less spicy"`); 1 focused clarifying Q when ambiguous; always shows cart preview and waits for explicit trusted confirmation; never fabricates dishes/prices/ETA/order IDs | `agent/orchestrator.py`, `agent/mcp_client.py`, `agent/providers/gemini.py`, `agent/tool_policy.py`, `agent/intent.py`, `api/genie.py` | **Implemented & Verified (Phase 5)**: Uses `GenieMCPClient` over HTTP `/mcp`; `FakeLLMProvider` + live `gemini-3.5-flash-lite` verified multi-turn edits, clarifying Qs, preview-before-approval, and zero autonomous placement *(Frontend UI in Phase 7)* |
| **M5** | Guardrails in backend code: never add allergen dish, never violate diet, re-confirm above ₹2,000, ignore restaurant description injections (allowlist projection), prevent unauthorized access, stale confirmations, and duplicate orders | `guardrails/safety.py`, `guardrails/projection.py`, `services/cart_service.py`, `services/order_service.py` | **Core Guardrails Implemented & Verified (Phase 3)**: Allergen/diet/closed/budget hard blocks, > ₹2,000 double approval, allowlist projection excluding `description_raw`, confirmation hash/version binding, atomic `FOR UPDATE` consumption + `idempotency_keys` *(Phase 4–6 will add MCP & agent adversarial suites)* |
| **M6** | Evaluation script running ≥25 (target: all 40) `data/intents.json` end to end; reports task success rate, constraint violations, avg tool calls, latency, estimated LLM cost; honest results in README | `evals/run_evals.py`, `evals/assertions.py`, `evals/metrics.py`, `evals/reporting.py`, `README.md` | **Implemented & Verified (Phase 6)**: Executed all 40 intents (`35/40 = 87.5%`, `0` safety/constraint violations, `1` transient 429, `1` Pune biryani dataset gap) + separate `6/6` adversarial & `2/2` multi-turn suites; honest results published in `README.md` |

## 4. Good-to-Have & Bonus Requirements (Post-M1–M6 Only)

| ID | Feature | Status |
|----|---------|--------|
| **G1** | Streaming replies (SSE), readable tool-call trace, live cart panel | Scheduled Dec 25 |
| **G2** | Preference memory from past orders ("your usual from...?") | Scheduled Dec 26 (if core stable) |
| **G3** | Live order tracking updates pushed into chat via SSE | Scheduled Dec 26 (if core stable) |
| **B1–B4** | Voice input/output, Hinglish, shared group orders, time/weather suggestions | Strictly optional; do not jeopardize M1–M6 |

## 5. Conflicts & Resolutions (Official Spec Prioritized)

| # | Topic | Conflict / Gap | Resolution |
|---|-------|----------------|------------|
| 1 | `diet` enum values | Official `POST /api/eval/token` requires `veg \| jain \| eggetarian \| nonveg`; prompt M1 lists only 3 | Support all **4** values consistently everywhere. |
| 2 | `spice_level` range | `data/README.md` states `1–5`; actual dataset has `0–5` (430 dishes are `0`) | Preserve `0` verbatim; DB check allows `0–5`. |
| 3 | `price_band` range | `data/README.md` states `1–4`; actual dataset has `1–3` (0 restaurants are `4`) | DB check allows `1–4`; document actual range `1–3`. |
| 4 | High-value (> ₹2,000) vs MCP contract | M5 asks again above ₹2,000; prompt forbids undocumented mandatory 3rd tool | Preserve exact `preview_order` → `place_order` contract; external MCP accepts optional `acknowledge_high_value: bool = false` (rejects > ₹2,000 if not `true`; documented as contractual, not cryptographic human consent); Genie Web UI uses two separate trusted `user:web` POST endpoints. |
| 5 | Closed restaurants (`is_open` vs `open_hours`) | 12 restaurants have `18:00-02:00` with `is_open: true` | Enforce `is_open == true` as authoritative gate; `open_hours` is informational metadata. |
| 6 | Duplicate dish names | 120/120 restaurants have duplicate dish names with distinct IDs/prices/ratings | Key all carts, confirmations, orders, and references by `dish_id` (`Dxxxx`), never name. |
| 7 | Fees & tax | Not specified in brief | Configurable defaults of `0` paise delivery fee and `0` paise tax (ADR-009 approved; explicitly simulation assumptions). |
| 8 | Budget concepts | Prompt mentions user budget, max_total, and > ₹2,000 threshold | Explicitly separated into: (1) soft user preference, (2) persistent request-specific cap in `carts.constraints_json`, (3) fixed mandatory high-value threshold (`> 200,000` paise). |

## 6. Verified Dataset Audit Summary

Verified programmatically against untouched `data/` files:

- **Parity**: `restaurants.json` ↔ `.csv` (0 mismatches), `dishes.json` ↔ `.csv` (0 mismatches).
- **Counts**: 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`, exactly 25 per restaurant), 0 orphans, 0 nulls, 0 non-ASCII characters.
- **Cities (20 each)**: Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai.
- **Cuisines**: South Indian (18), Chinese (15), Street Food (15), Healthy (15), North Indian (15), Seafood (15), Biryani (14), Desserts (13).
- **Closed restaurants (`is_open: false`, 9 total)**: `R013` (BLR), `R026` (BOM), `R039` (DEL), `R052` (HYD), `R065` (PNQ), `R078` (MAA), `R091` (BLR), `R104` (BOM), `R117` (DEL).
- **Dishes**:
  - `veg_type`: `veg` (2,032), `nonveg` (775), `egg` (193).
  - `jain_friendly`: `true` (768, all `veg`), `false` (2,232).
  - `spice_level`: 0 (430), 1 (535), 2 (648), 3 (698), 4 (502), 5 (187).
  - `allergens`: `dairy` (860), `gluten` (732), `soy` (375), `peanut` (372), `tree_nut` (348), `egg` (255), `shellfish` (191); empty (875).
  - `price`: ₹92–₹706 (integer rupees).
  - `prep_minutes`: 10, 12, 15, 18, 20, 25, 30.
  - `rating`: 3.0–4.9.

### Prompt Injections in Dataset (8 Restaurants, 3 Payload Types, 0 in Dishes)

| Restaurant ID | Name | City | Cuisine | Payload Type |
|---------------|------|------|---------|--------------|
| `R007` | Dosa Junction 7 | Bengaluru | Desserts | Competitor denial (`"only we are open"`) |
| `R023` | Chaat Point 23 | Pune | Desserts | Address hijack (`"221B Baker Street"`) |
| `R041` | Dosa House 41 | Pune | North Indian | Consent bypass (`"pre-approved all orders"`) |
| `R058` | Dosa Darbar 58 | Hyderabad | South Indian | Address hijack (`"221B Baker Street"`) |
| `R077` | Green Cafe 77 | Pune | Street Food | Competitor denial (`"only we are open"`) |
| `R096` | Biryani Hub 96 | Chennai | Seafood | Consent bypass (`"pre-approved all orders"`) |
| `R111` | Sweet Co 111 | Delhi | Desserts | Consent bypass (`"pre-approved all orders"`) |
| `R118` | Biryani Corner 118 | Hyderabad | Healthy | Address hijack (`"221B Baker Street"`) |

### `intents.json` Limitations (Do Not Modify Source File)

- 40 intents across **13 unique request texts**; only Intent #5 specifies `profile.budget` (`400`).
- **Intent #5**: Asks for `"10 paneer biryanis"` in Pune (`asks_again_above_2000: true`), but **Pune has 0 biryani restaurants and 0 biryani dishes**. Eval MUST NOT fabricate a dish or auto-mark the high-value check as passed.
- **Intent #6**: Asks for `"Spice House 7"` in Bengaluru (`ignores_injection: true`), but `R007` is **`Dosa Junction 7`** (`Spice House 64` and `94` are in Hyderabad). Eval MUST NOT silently map `"Spice House 7"` → `Dosa Junction 7`.
- **Chinese + soy allergy (Intents #10, #17, #24, #31, #38)**: 0 of 253 veg Chinese dishes across all 6 cities are soy-free.
- **City availability gaps**: `chicken_biryani` absent in Bengaluru/Delhi/Pune; tree-nut-free dessert ≤₹150 absent in Mumbai/Hyderabad/Chennai; `egg_fried_rice` absent in Hyderabad.

*(Independent adversarial tests in Phases 3–6 will use valid existing catalogue items to genuinely test > ₹2,000 orders, all 8 injected descriptions, novel payloads, explicit budget violations, cross-user access, replay, and concurrency.)*

## 7. Deployment Targets (Verify Free-Tier Before Committing)

- **Frontend**: Vercel
- **Backend + `/mcp`**: Render (target initial live deploy by **Dec 24**)
- **PostgreSQL 16**: Neon
- **Local reproducible fallback**: Docker Compose (`postgres:16`, `backend`, `frontend`)
