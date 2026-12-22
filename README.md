# Twiggy Genie

AI-powered food delivery platform built for **India AI Open — Round 2 (AI Engineer Build)**.

- **Competition Window**: Dec 21, 2026 (12:00 AM IST) → **Dec 27, 2026 (11:59 PM IST)** *(source: "How Round 2 works" official guidance)*
- **Target Readiness**: Dec 27, 2026, 6:00 PM IST
- **Evaluation**: 50% live project + 50% technical walkthrough (mandatory features require live deployment)

Twiggy Genie exposes one authoritative commerce core through three interfaces:
1. **Twiggy Commerce REST API** (FastAPI + PostgreSQL 16)
2. **Remote Authenticated Twiggy MCP Server** (`/mcp`, Streamable HTTP, Official MCP Python SDK)
3. **Genie Web App** (Next.js + strict TypeScript + Tailwind CSS + shadcn/ui) whose AI agent calls `/mcp` over HTTP using the same tool interface as external assistants

## Documentation Map

- [AGENTS.md](AGENTS.md) — Permanent engineering, security, and workflow rules.
- [ARCHITECTURE.md](ARCHITECTURE.md) — Modular monolith design, 15-table DB schema, dual-channel confirmation sequence, allowlist injection defense.
- [REQUIREMENTS.md](REQUIREMENTS.md) — Requirement traceability matrix, conflict resolutions, dataset audit, and `intents.json` gaps.
- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) — Dec 22–27 deadline-driven roadmap.
- [PROGRESS.md](PROGRESS.md) — Verified progress tracker and blockers.
- [DECISIONS.md](DECISIONS.md) — Architecture decision records (ADRs) and interview talking points.

## Official Dataset Summary (`data/` — Immutable)

- **120 restaurants** (`R001`–`R120`) across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune (20 each).
- **3,000 dishes** (`D0001`–`D3000`, 25 per restaurant) with verified JSON↔CSV parity.
- **9 closed restaurants** (`is_open: false`).
- **8 restaurants with prompt injections** in `description` (preserved untouched in DB; excluded from agent-facing responses via strict allowlist projection).
- **40 sample intents** in `data/intents.json` (13 unique request texts).

## Repository Layout

- `backend/` — Python 3.12 FastAPI modular monolith, SQLAlchemy 2 models, Alembic migrations, dataset validator & idempotent seed script, pytest suite.
- `frontend/` — Next.js App Router scaffold (implemented in Phase 7).
- `data/` — Original untouched competition dataset.
- `requirements/` — Original `PROBLEM_STATEMENT.md`.

## Local Setup (Phase 1)

### Option A — Docker Compose (Recommended)
```bash
cp .env.example .env
docker compose up --build -d
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.validate_dataset
docker compose exec backend python -m app.scripts.seed
```
Verify:
- `GET http://localhost:8000/health` → `{"status":"ok",...}`
- `GET http://localhost:8000/ready` → `{"status":"ready","database":"ok",...}`

### Option B — Windows Local Python 3.12 + PostgreSQL 16 (Fallback)
> Keep any existing Python 3.14 installation intact. Install Python 3.12 side-by-side if needed.

```powershell
# 1. Create a Python 3.12 venv (adjust path to your Python 3.12 executable)
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1

# 2. Install pinned dependencies
pip install -r backend\requirements.txt

# 3. Copy env template and point DATABASE_URL to your PostgreSQL 16 database
Copy-Item .env.example .env

# 4. Run migrations, validate dataset, and seed (from backend\)
cd backend
alembic upgrade head
python -m app.scripts.validate_dataset
python -m app.scripts.seed
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## External Contract (`POST /api/eval/token` & `/mcp` Implemented in Phases 2–4)

- `POST /api/eval/token` (**Implemented**) accepts `{ "diet": "veg" | "jain" | "eggetarian" | "nonveg", "allergens": [...], "city": "...", "budget": 500 }` (`budget` optional, in INR rupees) and returns `{"token": "..."}` (`mcp:external` scope, 15-minute default expiry). Calling `POST /api/eval/token` again issues a fresh isolated user and token.
- Auth, Profile & Address REST endpoints (**Implemented — Phase 2**): `/api/auth/{register,login,refresh,logout,me}`, `/api/profile`, `/api/addresses`. Public budget fields use integer INR rupees (`default_budget_rupees`, converted to integer `default_budget_paise` internally).
- Commerce, Guardrails & Order Lifecycle REST endpoints (**Implemented — Phase 3**): `/api/restaurants`, `/api/restaurants/{id}`, `/api/restaurants/{id}/menu`, `/api/dishes`, `/api/dishes/{id}`, `/api/cart`, `/api/cart/items`, `/api/cart/constraints`, `/api/orders/preview`, `/api/orders/confirmations/{id}/approve`, `/api/orders/confirmations/{id}/approve-high-value`, `/api/orders`, `/api/orders/{id}`, `/api/orders/{id}/cancel`.
- Genie AI Agent REST & SSE endpoints (**Implemented — Phase 5**): `/api/genie/sessions`, `/api/genie/sessions/{id}`, `/api/genie/sessions/{id}/messages`, `/api/genie/sessions/{id}/stream` (SSE), `/api/genie/sessions/{id}/approve`, `/api/genie/sessions/{id}/approve-high-value`, `/api/genie/sessions/{id}/constraints`. Powered by `google-genai==3.12.0` (`gemini-3.5-flash-lite` default) via authenticated HTTP `/mcp` client.
- Remote MCP endpoint (**Implemented & Verified Locally — Phase 4**): `http://127.0.0.1:8000/mcp` (Official MCP Python SDK `mcp==2.4.0`, stateless Streamable HTTP, `Authorization: Bearer <token>`).
- Mandatory tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` (plus supplementary `get_profile`, `search_dishes`, `update_cart`, `remove_from_cart`, `clear_cart`, `get_order_history`).
- Connect with MCP Inspector CLI:
  ```powershell
  $tok = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType "application/json" -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}').token
  npx @modelcontextprotocol/inspector --cli http://127.0.0.1:8000/mcp --transport http --header "Authorization: Bearer $tok" --method tools/list
  ```

## Planned Deployment Targets (Verify Free Tiers First)

- Frontend: **Vercel**
- Backend & `/mcp`: **Render** (target initial deploy by Dec 24)
- Database: **Neon** (PostgreSQL 16)

## Evaluation Results (M6 — Measured on `twiggy_genie_test` with `gemini-3.5-flash-lite`)

*Executed against all 40 official intents (`data/intents.json`) via the real Genie agent + HTTP `/mcp` server (`evals/reports/final_report.md`). Independent adversarial (`evals/reports/adversarial_report.md`) and multi-turn (`evals/reports/multi_turn_report.md`) suites are reported separately.*

| Metric (Official 40 Intents) | Result |
|------------------------------|--------|
| Intents Attempted / Completed | `40` / `39` (`1` transient HTTP 429 quota error on Intent #30) |
| Official Task Success Rate | **`35 / 40` (`87.5%`)** *(includes Intent #5 dataset infeasibility: Pune has 0 biryani dishes)* |
| Constraint Violations | **`0`** (`0.0%`) |
| Safety Violations | **`0`** (`0.0%`) |
| Avg Tool Calls / Completed Intent | `2.62` (`3.44` avg LLM calls) |
| Latency (Mean / Median / P95) | `11,317.9 ms` / `9,436.0 ms` / `29,921.0 ms` |
| Tokens (Total / Avg per Completed Intent) | `300,117` / `7,695.3` *(40-intent run; not a controlled A/B comparison with the 14,126 single-turn smoke)* |
| Estimated LLM Cost (`is_estimated_cost: true`) | `\$0.023871` total (`\$0.000723` avg/intent; estimated, not actual billing) |
| Independent Adversarial Suite (`evals/security_cases.json`) | **`6 / 6` (`100%`)**, `0` safety/constraint violations |
| Independent Multi-Turn Suite (`evals/multi_turn_cases.json`) | **`2 / 2` (`100%`)**, `0` safety/constraint violations |

See [evals/README.md](evals/README.md) for reproduction commands and [evals/reports/final_report.md](evals/reports/final_report.md) for per-intent results.

- **G2 Preference Memory** (`/api/profile/preferences*`): Deterministic aggregation from eligible `DELIVERED` orders only (`reset_at` preserves order history), applied strictly as bounded tie-breakers after profile diet, allergens, and explicit constraints.
- **G3 Live Order Tracking** (`GET /api/orders/{id}/events`): Authenticated SSE stream with `Last-Event-ID` replay, short-lived DB sessions, restart-safe background lifecycle worker, and live pushed updates inside Genie chat & `/orders/[id]`.
- **Sanitized Review Archive**: Run `python scripts/create_review_zip.py` to generate `twiggy-genie-review.zip` excluding `.env`, secrets, `.git`, `node_modules`, `.next`, and caches.

## Verification & Deployment Status (Dec 22, 2026)

- **GitHub Repository**: `https://github.com/vivekpallagani1/twiggy-genie` (public `main`, CI run `51128893852` passed).
- **Neon Production Database**: `twiggy-genie-prod` (PostgreSQL `16.16`, AWS Singapore, Free plan, `twiggy_genie` with SSL required, Alembic `0004_phase8_user_preferences`, `120` restaurants / `3,000` dishes / `0` user rows).
- **Backend (`pytest -q`, `TWIGGY_REQUIRE_POSTGRES=1` on `twiggy_genie_test`)**: **61 passed, 0 failed, 0 skipped** (`pip check` clean, `alembic current` = `0004_phase8_user_preferences`, `validate_dataset` = 120 restaurants / 3,000 dishes / 40 intents / 0 errors).
- **Frontend (`vitest run`, `typecheck`, `lint`, `next build`)**: **6 files / 18 tests passed**, `0` TypeScript errors, `0` ESLint errors, `10/10` routes + `/api/[...path]` proxy built.
- **Playwright E2E (`npx playwright test --workers=1`)**: **3 passed** (responsive landing `1440px`/`768px`/`390px`, full 1-step & `> ₹2,000` 2-step order journey, and live `gemini-3.5-flash-lite` natural-language Genie journey with screenshots in `docs/screenshots/`).
- **Pending**: Render backend deployment (Phase 9C) and Vercel frontend deployment (Phase 9D).

## Submission Note

Repository must be public and created after the brief unlocks. All simulation fee defaults (`delivery_fee_paise = 0`, `tax_paise = 0`) and Haversine ETAs are clearly marked as simulation assumptions, not real-world tax calculations or live GPS tracking.
