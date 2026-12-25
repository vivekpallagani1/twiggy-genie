# PROGRESS.md — Development Progress Tracker

> Updated at the end of every phase using **actual executed verification evidence**. Never mark items complete without proof.

## Current Status

- **Competition Deadline**: Dec 27, 2026, 11:59 PM IST (Target ready: 6:00 PM IST Dec 27)
- **Active Phase**: Phase 6 — Official 40-Intent Evaluation Harness, Adversarial Testing & Optimization *(Complete & Verified — awaiting approval to begin Phase 7)*
- **Last Updated**: 2026-12-22

## Completed (With Executed Evidence)

- [x] **Phase 0**: Discovery, dataset audit, official-vs-prompt conflict reconciliation, persistent docs.
- [x] **Phase 1 Implementation & Targeted Hardening**:
  - Added root `.dockerignore` excluding `.env`, `.git`, `.venv`, `node_modules`, caches, build artifacts, and `*.zip` while preserving `backend/` and `data/`.
  - Hardened `docker-compose.yml` to bind PostgreSQL (`5432`), backend (`8000`), and frontend (`3000`) strictly to `127.0.0.1`.
  - Hardened `backend/app/core/config.py`:
    - Production/staging rejects placeholder/short `JWT_SECRET_KEY` and unsafe default DB passwords.
    - Mandatory INR 2,000 high-value confirmation threshold (`200,000` paise) cannot be weakened via env (`le=200_000, gt=0`).
    - Added `db_connect_timeout_seconds` (default `5`, bounds `1..60`), passed to SQLAlchemy & Alembic `connect_args`.
    - Added `escape_alembic_url()` for percent-encoded DB passwords.
  - Hardened `backend/alembic/env.py` to escape `%` for configparser and construct online engines directly from raw `database_url` with `connect_timeout`.
  - Synchronized `backend/requirements.txt` and `backend/pyproject.toml` with PyPI-verified release versions (`SQLAlchemy==2.0.59` Dec 4 2026, `alembic==1.20.1` Oct 21 2026, `psycopg[binary]==3.3.10` Dec 8 2026, `pytest==9.2.0` Oct 27 2026 — clean Python 3.12 install still pending).
  - Expanded `backend/tests/test_config.py` and `backend/tests/test_db_constraints.py` (all 15 tables, exact IDs, 8 injected descriptions, separate-commit seed idempotency, partial-unique active cart & default address, duplicate order `cart_id`/`confirmation_id`/`order_events`, invalid diet/quantity/spice/totals, operation-scoped idempotency, production safety guard, and strict mode `TWIGGY_REQUIRE_POSTGRES=1`).
  - Recorded upcoming Phase 2–4 auth/authorization security invariants in `AGENTS.md` and `IMPLEMENTATION_PLAN.md`.
- [x] **Executed Locally (Python 3.14.7)**:
  - `python -m compileall -q app alembic tests` → exit `0`.
  - `python -m app.scripts.validate_dataset` → exit `0` (`valid: true`, 120 restaurants, 3,000 dishes, 40 intents, 9 closed, 0 orphans, 0 JSON↔CSV mismatches, 8 suspected injections, 120/120 duplicate dish-name restaurants, `spice_level=0`: 430, `price_band`: `{1:29, 2:56, 3:35}`).
  - `python -m unittest tests.test_config tests.test_dataset_validation -v` → **11/11 passed** in `0.073s`.
  - Verified all 6 files in `data/` remain untouched (`22-12-2026 11:04:07`).
- [x] **Independent Review Results (Provided by User, Python 3.13.5)**:
  - Dataset validation: PASS; ORM model loading (15 tables, relationships): PASS; Offline Alembic SQL generation: PASS; Pytest: 13 collected, 10 passed, 3 skipped (PostgreSQL unavailable), 0 failed. *(Does not verify Python 3.12 or pinned versions.)*

- [x] **Phase 1 Live Runtime & Docker Verification (Completed 2026-12-22)**:
  - `docker compose config -q` → exit `0`.
  - `docker compose build backend` & `docker compose up -d postgres backend --wait` → both `twiggy-postgres` (`postgres:16-alpine`) and `twiggy-backend` (`python:3.12-slim`) running and `healthy`.
  - Runtime versions: `Python 3.12.16`, `psql (PostgreSQL) 16.16`, Docker Engine `29.10.2`, Docker Compose `v5.8.1`.
  - `pip check` → `No broken requirements found.` (all pinned versions installed: `fastapi==0.141.1`, `uvicorn==0.52.4`, `pydantic==2.13.4`, `pydantic-settings==2.15.0`, `python-dotenv==1.2.3`, `SQLAlchemy==2.0.59`, `alembic==1.20.1`, `psycopg==3.3.10`, `httpx==0.28.1`, `pytest==9.2.0`).
  - `alembic upgrade head` → `0001_initial_schema (head)`; `alembic current` → `0001_initial_schema (head)`; `alembic check` → `No new upgrade operations detected.`
  - Verified all **15** application tables exist in PostgreSQL (`addresses`, `audit_logs`, `cart_items`, `carts`, `chat_messages`, `chat_sessions`, `confirmations`, `dishes`, `idempotency_keys`, `order_events`, `order_items`, `orders`, `refresh_tokens`, `restaurants`, `users`), plus `alembic_version`.
  - `python -m app.scripts.validate_dataset` → `valid: true`, 120 restaurants, 3,000 dishes, 40 intents, 9 closed restaurants, 0 orphans, 8 suspected injections.
  - `python -m app.scripts.seed` run twice in separate committed transactions → both runs returned `restaurants: 120`, `dishes: 3000`, `closed_restaurants: 9`, `flagged_suspected_injections: 8` (0 duplicates).
  - Updated `backend/tests/test_db_constraints.py` to reject both `staging` and `production` environments for mutating database tests.
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against dedicated test database `twiggy_genie_test` → **19 collected, 19 passed, 0 failed, 0 skipped** in `2.96s` (including all 5 PostgreSQL 16 integration tests).
  - Live HTTP verification: `GET http://127.0.0.1:8000/health` (`200 OK`, `{"status":"ok","service":"Twiggy Genie API","environment":"development"}`) and `GET http://127.0.0.1:8000/ready` (`200 OK`, `{"status":"ready","database":"ok","error_type":null}`, backed by `SELECT 1`).
- [x] **Phase 2 — Auth, Profiles, Addresses & `POST /api/eval/token` (Completed 2026-12-22)**:
  - Closed Phase 1 test DB safety gap via `backend/tests/db_guard.py`: mutating PostgreSQL tests require an explicit `*_test` database (`twiggy_genie_test`) and reject `twiggy_genie`, `staging`, and `production`.
  - Added `argon2-cffi==25.1.0`, `PyJWT==2.15.1`, and `email-validator==2.4.0` to `requirements.txt` & `pyproject.toml`; rebuilt `backend` container and verified `pip check` (`No broken requirements found.`).
  - Applied Alembic migration `0002_phase2_auth_profile` (`users.city`, `users.is_active`, `addresses.deleted_at`, `refresh_tokens.family_id`); `alembic current` → `0002_phase2_auth_profile (head)`; `alembic check` → `No new upgrade operations detected.`
  - Verified dev dataset counts unchanged (`restaurants: 120`, `dishes: 3000`, `closed: 9`, `flagged: 8`).
  - Implemented Argon2id hashing, HS256 PyJWT (`sub`, `iss`, `aud`, `exp`, `iat`, `typ`, `scope`, `jti`), refresh rotation + reuse family revocation, `HttpOnly` `SameSite=Lax` refresh cookie, in-memory sliding-window auth rate limiter, centralized `require_scopes` / `require_web_user` dependencies, `/api/auth/*`, `/api/profile`, `/api/addresses/*`, and `POST /api/eval/token`.
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **29 collected, 29 passed, 0 failed, 0 skipped** in `5.71s`.
  - Live HTTP smoke tests against `http://127.0.0.1:8000` passed for `/health`, `/ready`, `/api/auth/{register,login,me,refresh,logout}`, `/api/profile`, `/api/addresses`, cross-user `404` isolation, and `/api/eval/token` (`200`, `403` on `/api/profile`).
- [x] **Phase 3 — Commerce API, Guardrails, Cart, Confirmation & Order Lifecycle (Completed 2026-12-22)**:
  - Closed Phase 2 gaps: `city` profile edits bump `profile_version` and invalidate pending confirmations; added `Origin`/`Referer` CSRF check on cookie-authenticated `/api/auth/{refresh,logout}`; enforced consistent `User -> Cart -> Address -> Confirmation` `FOR UPDATE` locking.
  - Implemented deterministic guardrails (`backend/app/guardrails/safety.py`, `projection.py`), Haversine ETA (`eta_service.py`), integer-paise pricing (`pricing_service.py`), catalogue/menu search (`catalogue_service.py`, `api/restaurants.py`), cart (`cart_service.py`, `api/cart.py`), preview/approvals/atomic placement/tracking/cancellation (`order_service.py`, `api/orders.py`), and restart-safe lifecycle simulator (`simulator_service.py`).
  - `pip check` → `No broken requirements found.`; `alembic current` → `0002_phase2_auth_profile (head)`; `alembic check` → `No new upgrade operations detected.`
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **43 collected, 43 passed, 0 failed, 0 skipped** in `17.10s`.
  - Live HTTP commerce smoke tests passed against `http://127.0.0.1:8000` (safe veg order `201`, allergen block `422`, closed restaurant block `422`, missing confirmation `404`, stale confirmation `409`, high-value > ₹2,000 double approval `409` → `201`, cross-user isolation `404`).
- [x] **Phase 4 — Remote Authenticated `/mcp` Server & Real Protocol Verification (Completed 2026-12-22)**:
  - Applied Phase 3 security corrections: monotonic constraint tightening in `cart_service._merge_constraints` (`CONSTRAINT_RELAXATION_FORBIDDEN`), `DELETE /api/cart/constraints` (`user:web` only), runtime channel validation in `order_service.place_order`, persisted high-value challenge (`0003_phase4_high_value_challenge` migration: `high_value_challenge_id`, `high_value_challenge_issued_at`), `populate_existing=True` on `FOR UPDATE` locks, and optional cookie-only refresh mode (`X-Refresh-Mode: cookie`).
  - Installed official MCP Python SDK `mcp==2.4.0` (`MCPServer`, stateless Streamable HTTP at `/mcp`) with per-request `MCPBearerAuthMiddleware` (`ContextVar` principal isolation, `mcp:external` / `agent:internal` scope enforcement, active user check).
  - Implemented all 8 mandatory tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) and 6 supplementary tools (`get_profile`, `search_dishes`, `update_cart`, `remove_from_cart`, `clear_cart`, `get_order_history`).
  - `pip check` → `No broken requirements found.`; `alembic current` → `0003_phase4_high_value_challenge (head)`; `alembic check` → `No new upgrade operations detected.`
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **46 collected, 46 passed, 0 failed, 0 skipped** in `20.08s` (including real Streamable HTTP MCP protocol & adversarial tests).
  - Verified live `http://127.0.0.1:8000/mcp` via official `mcp==2.4.0` `streamable_http_client` (`14` tools, full order placed) and official `@modelcontextprotocol/inspector --cli` (`tools/list` and `tools/call search_restaurants`).
  - Prepared `DEPLOYMENT.md` for Render + Neon + Vercel public HTTPS deployment (public deploy pending user hosting account/GitHub approval).
- [x] **Phase 5 — Genie AI Agent, Gemini Integration & Multi-Turn Orchestration (Completed 2026-12-22)**:
  - Applied Phase 4 corrections: tightened diet/spice/ETA/allergen filters on MCP tools, server-enforced destructive permissions (`cancel_order`, `clear_cart`) for `agent:internal` via `dops` JWT claim, typed Pydantic output schemas on MCP tools, and DNS rebinding `MCP_ALLOWED_HOSTS` protection.
  - Installed `google-genai==3.12.0` (`pip check` passed); verified live model availability on account (`gemini-2.5-flash` returned `404` for new users; `gemini-3.5-flash-lite` verified live with `thought_signature` preservation in multi-turn tool calling).
  - Implemented `agent/providers/{base,gemini}.py`, `agent/mcp_client.py` (HTTP Streamable `/mcp`), `agent/tool_policy.py`, `agent/intent.py`, `agent/context.py`, `agent/prompts.py`, `agent/orchestrator.py`, and `api/genie.py` (`/api/genie/sessions*`, `/stream` SSE, `/approve`, `/approve-high-value`, `/constraints`).
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **50 collected, 50 passed, 0 failed, 0 skipped** in `24.45s`.
  - Live `gemini-3.5-flash-lite` + `/mcp` smoke test passed: ambiguous clarification (`200`), safe veg recommendation + `search_dishes -> add_to_cart -> preview_order` (`10.59s`, `14,126` tokens, `3` tools, `0` orders before approval), multi-turn `"make it two"` (`update_cart -> preview_order`, `4.83s`, `7,822` tokens), and trusted `/approve` (`ORDER_PLACED`).
- [x] **Phase 6 — Official 40-Intent Eval Harness, Adversarial Suite & Optimization (Completed 2026-12-22)**:
  - Resolved Phase 5 review findings: fixed `within 30 minutes` budget-vs-ETA regex bug (`intent.py`), added multi-allergen & unknown-allergen clarification (`intent.py`), guarded destructive intent against negations/questions/quotes, added explicit `ALLOWED_INTERNAL_AGENT_TOOLS` allowlist (`tool_policy.py`), added `expected_confirmation_id` snapshot binding (`ApproveSessionRequest`), and implemented incremental real-time `stream_genie_turn` SSE delivery (`orchestrator.py`).
  - Optimized agent token consumption from `14,126` avg tokens/turn down to `7,695.3` avg tokens/intent (`_compact_tool_result_for_llm`, bounded 6-message history, schema declaration caching, `limit=5` search bounds).
  - Built `evals/` (`run_evals.py`, `assertions.py`, `metrics.py`, `reporting.py`, `security_cases.json`, `multi_turn_cases.json`, `README.md`).
  - `pytest -v` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **56 collected, 56 passed, 0 failed, 0 skipped** in `28.43s`.
  - Official 40-intent eval (`gemini-3.5-flash-lite` on `twiggy_genie_test`, `evals/reports/final_report.md`): **40/40 attempted**, **39/40 completed**, **35/40 passed (`87.5%`)**, **`0` constraint violations**, **`0` safety violations**, `2.62` avg tools, `11,317.9 ms` avg latency, `7,695.3` avg tokens, `\$0.023871` estimated total cost.
  - Independent Adversarial (`6/6`, `100%`) & Multi-Turn (`2/2`, `100%`) suites passed with `0` safety/constraint violations.

- [x] **Phase 7 — Production Next.js Frontend, Genie Streaming Chat (G1) & Trusted Confirmation UI (Completed 2026-12-22)**:
  - Addressed Phase 6 eval assertion review items (`evals/assertions.py` snapshot/OrderItem inspection, explicit ETA/spice independent checks, dynamic dataset infeasibility detection; `backend/app/agent/prompts.py` explicit-order preview rule; `tests/test_phase6_regressions.py` new regression test).
  - Built complete Next.js 15 App Router + React 19 + TypeScript (strict) + Tailwind CSS frontend (`frontend/src/`):
    - Public landing page (`/`), Login (`/login`), Registration (`/register`), Profile & Address Management (`/profile`), Restaurant Discovery (`/restaurants`) & Menu (`/restaurants/[id]`), Genie Streaming Workspace (`/genie`), Order History (`/orders`) & Order Tracking (`/orders/[id]`).
    - Browser auth architecture: in-memory access token only, `HttpOnly` `SameSite=Lax` refresh cookie (`X-Refresh-Mode: cookie`, `credentials: "include"`), single-flight refresh mutex (`refreshCookieSession`), zero tokens in `localStorage`, multi-origin `CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000` in `.env` / `.env.example` / `config.py`.
    - Incremental SSE parser (`IncrementalSSEParser`, `consumeSSEStream`) handling partial chunks, multi-event chunks, UTF-8 boundaries, and `AbortController` over `POST /api/genie/sessions/{id}/stream` (G1).
    - Trusted 1-step (`≤ ₹2,000`) and separate 2-step (`> ₹2,000`) `OrderConfirmationCard` bound to `expected_confirmation_id` + per-click `Idempotency-Key`, disabling stale/expired previews on cart mutation.
    - Order tracking with interim Phase 7 polling (`8s` interval; Phase 8 adds live pushed SSE).
    - Multi-stage production `frontend/Dockerfile` (`output: "standalone"`) running cleanly via `docker compose --profile web up -d --build --wait`.
  - Frontend verification: `npm run typecheck` (`0` errors), `npm run lint` (`No ESLint warnings or errors`), `npm test` (`3` files, `7` tests passed), `npm run build` (`10/10` routes built).
  - Playwright E2E (`npx playwright test` against live Docker stack): **2/2 passed in 8.6s** (1440px/768px/390px responsive overflow check + full authenticated register/address/reload/browse/1-step order/track/>₹2,000 2-step order journey).
  - Backend verification: `pip check` passed, `alembic current` (`0003_phase4_high_value_challenge (head)`), `alembic check` passed, `pytest -q` with `TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`: **57 passed, 0 failed, 0 skipped** in `34.82s`.

- [x] **Phase 8 — G2 Preference Memory, G3 Live Order Tracking & Hardening (Completed 2026-12-22)**:
  - **Credential Security Verification**: Verified `.env` and `.env.*` are excluded in `.gitignore` and `.dockerignore`; verified no `.git` repository exists yet and zero hardcoded API keys or private keys exist across `backend/`, `evals/`, `frontend/src/`, and `*.md`.
  - **G2 Preference Memory**:
    - Added `UserPreference` model (`backend/app/models/preference.py`) and Alembic migration `0004_phase8_user_preferences` (`user_preferences` table).
    - Implemented deterministic, idempotent aggregation from `DELIVERED` orders only (`backend/app/services/preference_service.py`), excluding `CANCELLED` and non-delivered orders, supporting `reset_at` timestamp semantics (preserving order history) and `personalization_enabled` toggle.
    - Added `GET /api/profile/preferences`, `DELETE /api/profile/preferences`, and `PATCH /api/profile/preferences/settings` (`user:web` scope only; `mcp:external` rejected `403`).
    - Integrated bounded preference ranking into `catalogue_service.py` (`search_restaurants`, `search_dishes`) and `mcp_server/server.py` strictly AFTER profile diet, allergens, availability, and explicit request constraints, plus compact grounded preference notes in `agent/prompts.py` & `agent/orchestrator.py`.
    - Added G2 Preference Memory card with personalization toggle, empty state, and reset confirmation dialog to `frontend/src/app/profile/page.tsx`.
  - **G3 Live Order Tracking & Pushed Genie Updates**:
    - Added periodic restart-safe lifecycle background worker (`_order_lifecycle_worker` in `backend/app/main.py` lifespan) using short-lived sessions and `populate_existing=True` row locks in `simulator_service.py`.
    - Implemented authenticated SSE endpoint `GET /api/orders/{order_id}/events` (`backend/app/api/orders.py`) with `order_snapshot`, `order_status_changed`, `order_delivered`, `order_cancelled`, `heartbeat`, `stream_complete`, `Last-Event-ID` replay, and immediate disconnect/terminal cleanup.
    - Built `LiveOrderTrackerCard.tsx` (SSE with `Last-Event-ID` reconnect, event deduplication, and polling fallback) and integrated it into `/orders/[id]` (replacing 8s polling) and `/genie` (live pushed updates in chat).
    - Hardened `OrderConfirmationCard.tsx` with live expiry tick and per-confirmation `Idempotency-Key` reset.
  - **Verification**:
    - `pip check` → `No broken requirements found.`; `alembic current` → `0004_phase8_user_preferences (head)`; `alembic check` → `No new upgrade operations detected.`
    - Backend `pytest -q` (`TWIGGY_REQUIRE_POSTGRES=1` against `twiggy_genie_test`): **59 passed, 0 failed, 0 skipped** in `35.80s`.
    - Frontend `npm run typecheck` (`0` errors), `npm run lint` (passed), `npm test` (`4` files, `8` tests passed), `npm run build` (`10/10` routes).
    - Playwright E2E (`npx playwright test` against live Docker stack): **2/2 passed in 13.8s**.

- [x] **Phase 9 — Deployment Readiness, CI/CD, Sanitized Archive & Live Gemini Browser Verification (Local Prep Completed 2026-12-22; Public Cloud Provisioning Pending Approval)**:
  - **Phase 8 Corrections**: Fixed `LiveOrderTrackerCard.tsx` premature stream closure (reconnects with `Last-Event-ID` unless status is `DELIVERED`/`CANCELLED`), reset tracking state/cursor/dedup on `orderId` change, removed unused `LIFECYCLE_STEPS` in `orders/[id]/page.tsx`, and added 2 unit regression tests (`10/10` Vitest tests passing).
  - **Sanitized Review Archive**: Created `scripts/create_review_zip.py` producing `twiggy-genie-review.zip` (`181` files, `.env` explicitly excluded and verified absent).
  - **Production Browser Auth & Render/Vercel Config**: Added same-origin SSE-capable Next.js proxy (`frontend/src/app/api/[...path]/route.ts`, `maxDuration=300`), updated `getApiBaseUrl()` to default to same-origin `""`, updated `backend/Dockerfile` for `${PORT:-8000}` + `--proxy-headers --forwarded-allow-ips='*'`, and auto-bound `agent_mcp_base_url` to `PORT` in `config.py`.
  - **CI/CD & Deterministic Test Provider**: Added `DeterministicTestProvider` (blocked in `staging`/`production`) and `.github/workflows/ci.yml` (Python 3.12 + PostgreSQL 16 + `alembic` + `validate_dataset` + `pytest`, Node 22 + `typecheck` + `lint` + `vitest` + `next build`).
  - **Live Gemini Natural-Language Browser E2E**: Added `frontend/tests/e2e/genie_nl.spec.ts` and ran all 3 Playwright specs sequentially against the live Docker stack with `gemini-3.5-flash-lite` (**3/3 passed in 36.5s**), capturing `docs/screenshots/genie-preview.png` and `docs/screenshots/genie-tracking.png`.
  - **Full Verification**: `pip check` passed, `alembic current` (`0004_phase8_user_preferences`), `alembic check` passed, `validate_dataset` (`120` restaurants, `3,000` dishes, `40` intents, `0` errors), backend `pytest` (**59 passed, 0 failed, 0 skipped**), frontend `typecheck`/`lint`/`vitest` (**10/10**)/`next build` (**10/10**), Playwright (**3/3**).
- [x] **Phase 9A — Final Production Readiness, Security Gate & Sanitized Preparation (Completed 2026-12-22; Git Commit & Cloud Provisioning Awaiting User Inputs/Approval)**:
  - **Architecture Decision**: Confirmed final stack **GitHub → Vercel (`frontend/`) → Render (`backend/`) → Neon (PostgreSQL 16) → Google Gemini**; Firebase cancelled and unused.
  - **Production Hardening**: Added conservative SQLAlchemy pool limits (`pool_size=5, max_overflow=5, pool_recycle=300`) in `backend/app/db/session.py` for Neon free-tier compatibility and enforced `Cache-Control: no-store` fallback on `frontend/src/app/api/[...path]/route.ts`.
  - **Secret Scan**: Scanned intended public repository tree (`PUBLIC_TREE_SECRET_FINDINGS: 0`); local `.env` preserved with rotated PostgreSQL password (`POSTGRES_PASSWORD` & `DATABASE_URL` synchronized).
  - **Verification**:
    - Docker stack (`twiggy-postgres`, `twiggy-backend`, `twiggy-frontend`): all **Healthy** (`/health` `200`, `/ready` `200`, `http://127.0.0.1:3000/` `200`, `alembic current` = `0004_phase8_user_preferences`, `120` restaurants, `3,000` dishes, `6` cities).
    - Backend (`twiggy_genie_test`, `TWIGGY_REQUIRE_POSTGRES=1`): `pip check` clean, `alembic check` clean, `pytest -q` **59 passed, 0 failed, 0 skipped** in `37.09s`.
    - Real Gemini end-to-end smoke (`gemini-3.5-flash-lite` over live API): Turn 1 `["search_dishes", "add_to_cart", "preview_order"]` (`10,166` tokens, `34,454 ms`); Turn 2 `"make it two"` (`14,509` tokens, `25,846 ms`); `0` orders before approval → approved `PLACED` (`₹368`) → cross-user `404`.
  - **Blockers Awaiting User Input/Approval**:
    1. Confirmation that previously exposed **Gemini API key** and **JWT signing secret** have been rotated.
    2. Preferred **Git `user.name` and `user.email`** (not configured globally) before `git init -b main` and initial commit.
    3. Explicit approval to publish to GitHub and begin Phase 9B–9E cloud provisioning.
- [x] **Phase 9B — Public GitHub Publication & Neon Production Database Initialization (Completed 2026-12-22)**:
  - **Source-Review & CI Fixes**: Fixed `DEPLOYMENT.md` proxy trust/Docker context docs, added configurable `POST /api/eval/token` sliding-window rate limiting (`120/60s` default), enforced `Cache-Control: no-store` on authenticated/`Set-Cookie`/SSE/mutating proxy responses in `frontend/src/app/api/[...path]/route.ts`, and isolated CI test settings (`test_config.py`, `test_genie_agent.py`).
  - **GitHub & CI**: Published `main` to `https://github.com/vivekpallagani1/twiggy-genie` (`610dc648fdb6e2a67787ac887c658223c2ccd0b5`); GitHub Actions run `51128893852` (`Backend` + `Frontend`) passed (`conclusion=success`).
  - **Neon Production DB (`twiggy-genie-prod`, AWS Singapore, Free, PostgreSQL `16.16`, branch `production`, DB `twiggy_genie`)**: Verified `sslmode=require` + `LIBPQ_SSL_IN_USE=True`; ran `alembic upgrade head` → `0004_phase8_user_preferences (head)` (`alembic check` clean); ran `validate_dataset` and `seed` twice idempotently (`120` restaurants, `3,000` dishes, `6` cities × `20`, `111` open, `9` closed, `0` orphans, `2,032` veg, `775` nonveg, `193` egg, `768` Jain-friendly, `0` user/order/chat rows).
  - **Verification & Cleanup**: Backend `pytest` (`61 passed, 0 failed, 0 skipped`), Frontend `tsc`/`lint`/`vitest` (`18/18`)/`next build`, local Docker/PostgreSQL preserved (`120` restaurants, `3,000` dishes, `44` users, `42` orders), `.env.neon.tmp` deleted. Ready for Phase 9C (Render).
- [x] **Phase 9C — Render Production Backend & Remote `/mcp` Verification (Completed 2026-12-22)**:
  - **Deployed Service**: `https://twiggy-genie-backend-jtw8.onrender.com` (Singapore, Docker, Free plan, `backend/Dockerfile`, deployed commit `1f32ba31f21ff5b8d7fd5b94dd00529d5eff0a2e`, Neon PgBouncer `"prepare_threshold": None` fix active; CI run `51137292818` green).
  - **Public Health & Catalogue**: `/health` (`200`, `95.4–127.9 ms`, `environment=production`), `/ready` (`200`, `104.3 ms`, `database=ok`), `/api/restaurants` (`120`, `9` closed, `R007` injection stripped), `/api/dishes` (`3,000`).
  - **Auth & Eval Token**: Verified `HttpOnly`/`Secure`/`SameSite=Lax` cookie registration/login, CSRF `403`, refresh rotation + reuse `401`, cross-user `404`, logout revocation `401`, and `POST /api/eval/token` (`200`, `1545.4 ms`).
  - **Remote `/mcp` & Guardrails**: Verified all `14` tools (all 8 mandatory + 6 supplementary) via official MCP Python SDK (`129.6 ms` init), closed restaurant block, veg/allergen block, invalid/replay confirmation block, high-value `> ₹2,000` challenge, and cross-user isolation.
  - **Live Gemini, SSE & Security**: Verified `gemini-3.5-flash-lite` live SSE (`message_start`, `tool_start`/`tool_end`, `cart_updated`, `text_delta`, `message_complete`, `6,937` tokens, `10,961 ms`), `0` orders before approval, order SSE `order_snapshot` (`text/event-stream`, `210.1 ms`, cross-user `404`), preferences (`200`/`200`/`200`), evil CORS blocked, and untrusted `Host` on `/mcp` rejected (`403`).
  - **Local Preservation**: Local Docker & DB unchanged (`120` restaurants, `3,000` dishes, `44` users, `42` orders). Ready for Phase 9D (Vercel).
- [x] **Phase 9D & 9E — Vercel Frontend Deployment & Production E2E Verification (Completed 2026-12-23)**:
  - **Vercel Frontend**: Deployed `https://twiggy-genie-tau-sable.vercel.app` (Hobby, `frontend/` root, `BACKEND_INTERNAL_URL=https://twiggy-genie-backend-jtw8.onrender.com`, `NEXT_PUBLIC_API_BASE_URL` unset); Render `CORS_ORIGINS` updated and verified (`https://twiggy-genie-tau-sable.vercel.app` allowed, `evil.example.com` rejected).
  - **Browser & Lifecycle E2E**: Verified `390px`/`768px`/`1440px`/`1920px` responsive layouts (`0` overflow, `0` broken images), auth/cookies (`HttpOnly`, `Secure`, `SameSite=Lax`, reload persistence, duplicate/wrong-password errors, logout), standard commerce, live Gemini multi-turn SSE (`0` orders before approval), full `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` tracking without refresh + reload persistence, and G2 learned preferences (`South Indian (1)`, `₹343`).
  - **Guardrails, MCP & Smoke Eval**: Verified Jain/Eggetarian/Veg/allergen/closed-restaurant blocks, 8 injected restaurant descriptions stripped, SSE `Last-Event-ID` missed-event replay (`ACCEPTED` cursor → replayed `PREPARING`), all `14` remote `/mcp` tools, feasible multi-turn browser journey (`Kadai Paneer (Combo)` ₹184 → `"Actually, make it two."` ₹368 → explicit UI approval → `PLACED`), and 7-case bounded production smoke eval (`6/7` passed / `85.7%`, `0` violations, `$0.004309` est. cost; `official_1` hit `AGENT_MAX_ITERATIONS=8` due to `search_dishes` lacking `max_eta_minutes` filtering—fixed locally in `catalogue_service.py`, `mcp_server/server.py`, and `tool_policy.py` with `62/62` backend pytest passing, awaiting push/redeploy approval; official 40-intent baseline `35/40 = 87.5%` preserved). Screenshots saved in `docs/screenshots/production/` and summaries in `docs/verification/phase9e/`.
- [x] **Final Sprint — Production Login Recovery, Multilingual NLU, Global Animated Voice Genie & Walkthrough Prep (Completed 2026-12-25 locally; awaiting push/redeploy approval)**:
  - **Production Login Root Cause & Fix**: Reproduced Render Free-tier cold-start `502 (x-render-routing: no-deploy)` + `32.3s` wake-up exceeding the 30s frontend timeout; added `65s` auth timeouts, automatic `502/503/504` retries with cold-start UI notice (`api.ts`, `AuthProvider.tsx`, `login/page.tsx`, `register/page.tsx`), and JSON `503` handling in `/api/[...path]/route.ts`.
  - **Multilingual NLU**: Extended `backend/app/agent/intent.py`, `prompts.py`, and `orchestrator.py` for English, Hindi, Hinglish, Telugu, Telugu-English, spoken numbers, negated ordering, and validated `ui_action` navigation (`tests/test_nlu_multilingual.py`, 34+ cases).
  - **App-Wide Animated Voice Genie**: Added `GlobalGenieProvider`, `FloatingGenieAssistant`, `GenieCharacter` (layered 2.5D SVG + CSS states & lamp minimize/expand), `genieActions.ts` allowlisted routes, and `voice.ts` (`"Hey Genie"` wake word, `speechSynthesis` mouth-sync, feedback prevention) with Vitest tests (`voiceAndActions.test.tsx`).
  - **Walkthrough Prep**: Created `docs/WALKTHROUGH_PREP.md`.
- [x] **Final Production Release — English-Only Voice Genie, Barge-In, Complete Catalogue Search & Navigation (2026-12-25)**:
  - **English-Only Hands-Free Voice & Barge-In**: Configured `en-IN` English-only voice pipeline (`voice.ts`, `vadRecorder.ts`, `GlobalGenieProvider.tsx`, `POST /api/genie/transcribe`) with adaptive local VAD (`550ms` pre-roll, `1300ms` hangover, 30s inactivity window in `continuous_vad_gemini` fallback when browser `SpeechRecognition` hits `network`), echo cancellation, spoken barge-in interruption (`Stop`, `Wait`, `Stop talking`), and natural currency speech (`₹286` → `"286 rupees"`).
  - **Character-Only Floating Assistant & Chat History**: Enlarged draggable Blue Genie character (`floating` / `minimized` lamp) with temporary auto-expiring speech bubbles, compact controls, and database-backed `chat_sessions` / `chat_messages` persistence + session deletion on `/genie`.
  - **Application-Aware Navigation & Complete Catalogue**: Added `preferred_language` and `app_context` (`current_route`, `restaurant_id`, `order_id`) to `SendMessageRequest`, combined navigation + answering in `orchestrator.py` for Genie Chat (`/genie`), Track & Details (`/orders/{id}`), View Menu (`/restaurants/{id}`), Profile/Preferences, Cart, and scroll/back/forward actions; fixed `/restaurants` city filter race (`cityInitializedRef` + `requestSeqRef`); added token-reordered + Indian dish alias search and `has_more`/`next_offset` pagination in `catalogue_service.py`.
  - **Production URLs**: Frontend `https://twiggy-genie-tau-sable.vercel.app`, Backend `https://twiggy-genie-backend-jtw8.onrender.com`, MCP `https://twiggy-genie-backend-jtw8.onrender.com/mcp`. Historical 40-intent baseline (`35/40 = 87.5%`) preserved.
