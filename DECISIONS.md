# DECISIONS.md — Architecture Decision Records & Assumptions

> Concise log of key decisions, rationale, and trade-offs for engineering consistency and the 50% technical walkthrough interview.

## ADR-001: Modular Monolith Over Microservices
- **Status**: Accepted
- **Decision**: Build Commerce API, MCP Server (`/mcp`), and Genie Agent inside one FastAPI Python 3.12 application backed by PostgreSQL 16.
- **Why**: Single atomic transaction boundary for cart/confirmation/order state, clean module boundaries, straightforward Render + Neon deployment, and clear interview explainability.
- **Trade-off**: Scales vertically as one unit (appropriate for competition scope).

## ADR-002: Internal HTTP MCP Client for Genie Agent
- **Status**: Accepted
- **Decision**: Genie's orchestrator discovers and invokes tools via the official MCP Python SDK Streamable HTTP client against `/mcp` over localhost HTTP using a scoped `agent:internal` JWT, rather than calling Python services directly.
- **Why**: Exercises the exact same MCP transport, schemas, auth middleware, and allowlist projection as external clients.
- **Trade-off**: Adds a small localhost HTTP hop per tool call (exact latency to be measured in Phase 5/6).

## ADR-003: Support All 4 Diet Values (`veg`, `jain`, `eggetarian`, `nonveg`)
- **Status**: Accepted (official contract overrides prompt summary)
- **Decision**: Enum includes `veg`, `jain`, `eggetarian`, and `nonveg` everywhere.
  - `jain`: `veg_type == 'veg' AND jain_friendly == true`
  - `veg`: `veg_type == 'veg'`
  - `eggetarian`: `veg_type IN ('veg', 'egg')`
  - `nonveg`: `veg_type IN ('veg', 'egg', 'nonveg')`

## ADR-004: Integer Paise for All Monetary Arithmetic
- **Status**: Accepted
- **Decision**: Keep `dishes.price_rupees` (exact dataset integer) and store `price_paise = price_rupees * 100` (CHECK constraint enforced in DB). Use integer paise for all totals, budgets, and hashes.

## ADR-005: Deterministic State-Bound Confirmation ID in Code
- **Status**: Accepted
- **Decision**: `preview_order` creates a securely random, expiring (`10 min`) confirmation bound via SHA-256 hash to `user_id`, `cart_id`, `cart_version`, `profile_version`, `address_id`, `address_version` (+ full address snapshot), `constraints_snapshot_json`, canonical items/quantities/unit-prices, and `total_paise`. In-place address edits bump `address.version`, invalidating confirmations. `place_order` locks the row (`FOR UPDATE`), re-verifies every binding + live guardrails, and consumes it atomically once.
- **Why (Walkthrough)**: Probabilistic LLM prompts cannot prevent hallucination, injection, replay, or stale state races; DB-enforced single-use confirmation state can.

## ADR-006: Dual-Channel Consent & High-Value (`> ₹2,000`) Confirmation
- **Status**: Accepted (Conditionally Approved)
- **Decision**:
  - Preserve official external MCP 2-tool contract: `preview_order` → `place_order`.
  - Use server-signed JWT `scope` claims to separate `mcp:external` (external clients / evaluator), `agent:internal` (Genie orchestrator calling `/mcp`), and `user:web` (authenticated browser actions).
  - Internal Genie MCP client (`agent:internal`) is **blocked in backend code** from calling external `place_order`. First-party Genie orders can only be approved and placed via trusted `user:web` REST endpoints (first approval POST + separate second approval POST when `total_paise > 200,000`). These endpoints are NEVER exposed as agent-callable tools.
  - External MCP `place_order` (`mcp:external`) accepts optional `acknowledge_high_value: bool = false`. When `total_paise > 200,000` and it is not `true`, backend refuses placement with `HIGH_VALUE_CONFIRMATION_REQUIRED`.
- **Trust Boundary Disclosure**: On external MCP, a Boolean flag is a contractual guardrail against accidental single-shot high-value placement — it is **NOT** cryptographic proof of human consent inside a third-party UI.

## ADR-007: `is_open` Authoritative Over Wall-Clock `open_hours`
- **Status**: Accepted
- **Decision**: Enforce `restaurant.is_open == true` as the orderability gate; expose `open_hours` as metadata. Twelve dataset restaurants have `18:00-02:00` with `is_open: true` and must not break daytime evaluations.

## ADR-008: Dataset Quirks Preserved Verbatim
- **Status**: Accepted
- **Decision**: Do not edit `data/`. Allow `spice_level` `0–5` (430 zeros in dataset) and `price_band` `1–4` (1–3 in dataset). Key dishes strictly by `dish_id` (`D0001`–`D3000`) because 120/120 restaurants have duplicate dish names. Keep all 8 prompt-injected descriptions in `restaurants.description_raw`.

## ADR-009: Deterministic ETA, City Centroids & Zero Simulation Fees
- **Status**: Accepted (Approved by user)
- **Decision**:
  - Haversine great-circle distance × `1.3` road factor ÷ `20 km/h` (`3.0 min/km`), floored at `5 min`, rounded up (`ceil`).
  - Cart `prep_minutes = max(item.prep_minutes) + min(15, 2 * (total_qty - 1))`.
  - Configurable defaults: `DEFAULT_DELIVERY_FEE_PAISE=0`, `DEFAULT_TAX_PAISE=0`. **These are simulation assumptions, not real-world tax/GST calculations**, so totals match catalogue sums transparently.
  - Default `POST /api/eval/token` coordinates use dataset city centroids:
    - Bengaluru `(12.96801, 77.58710)`, Chennai `(13.06893, 80.27467)`, Delhi `(28.62248, 77.21457)`, Hyderabad `(17.38923, 78.48036)`, Mumbai `(19.05897, 72.87822)`, Pune `(18.51159, 73.87447)`.

## ADR-010: Single-Restaurant Active Cart With Historical Cart Support
- **Status**: Accepted
- **Decision**: Remove unconditional `UNIQUE` on `carts.user_id`. Use a partial unique index `(user_id) WHERE status = 'ACTIVE'` so users have at most one active cart while retaining historical `CONVERTED`/`CLEARED` carts. `orders.cart_id` has a `UNIQUE` FK to prevent duplicate conversion. Active cart persists `address_id` and `constraints_json`.

## ADR-011: Restart-Safe Order Lifecycle Simulator
- **Status**: Accepted
- **Decision**: Drive `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` from persisted `orders.placed_at` and stage durations rather than volatile in-memory timers. Protect `order_events` with `UNIQUE (order_id, to_status)` and transactional row locks so restarts, free-host sleep, or concurrent reads never drop progress or emit duplicate events.

## ADR-012: Allowlist-First Prompt Injection Defense
- **Status**: Accepted
- **Decision**: Exclude raw merchant `description_raw` from MCP tool outputs and LLM context via strict allowlisted projections built from structured fields (`id`, `name`, `city`, `cuisine`, `rating`, `is_open`, `open_hours`, `price_band`). Retain generic regex detection only as a secondary audit flag (`has_suspected_injection`); never hardcode around the 8 known IDs.

## ADR-013: LLM Provider & Deployment Stack
- **Status**: Accepted
- **Decision**: Use official `google-genai` SDK with a configurable Gemini Flash-family model (free quota; verify supported model ID before Phase 5 live integration). No LLM key required in Phase 1. Defer Ollama until mandatory features pass. Target **Vercel** (frontend) + **Render** (backend/`/mcp`) + **Neon** (PostgreSQL 16) after verifying free-tier compatibility; keep Docker Compose as reproducible local fallback. Never silently substitute SQLite for PostgreSQL.

## ADR-014: Phase 2 Auth Lifetimes, Refresh Family Rotation & Safe Address Deletion
- **Status**: Accepted (Engineering decisions, not official competition requirements)
- **Decisions**:
  - **Token lifetimes**: Short-lived access JWT defaults to `15 minutes` (`ACCESS_TOKEN_EXPIRE_MINUTES=15`); opaque refresh token defaults to `7 days` (`REFRESH_TOKEN_EXPIRE_DAYS=7`). Existing stateless access JWTs remain valid until `exp` after logout (unless the user account is disabled), while refresh tokens and their `family_id` are immediately revoked in PostgreSQL.
  - **Refresh token reuse detection**: Each login/register creates a `family_id` on `refresh_tokens`. Presenting an already-revoked refresh token immediately revokes the entire `family_id` and records a `REFRESH_TOKEN_REUSE` audit log.
  - **Browser cookie & CSRF**: Web auth endpoints set an `HttpOnly`, `SameSite=Lax` (`Secure` auto-enabled in staging/production) refresh cookie scoped to `path=/api/auth` to avoid storing long-lived credentials in `localStorage`.
  - **Rate limiting**: In-process sliding-window rate limiter (`AUTH_RATE_LIMIT_MAX_ATTEMPTS=20` per `60s` per IP) protects `/api/auth/{register,login,refresh}` without adding Redis.
  - **Safe address deletion**: Addresses referenced by `confirmations` are soft-deleted (`deleted_at` set, `is_default=false`, `version` incremented, pending confirmations invalidated) rather than hard-deleted, preserving historical `orders` and `confirmations` integrity.

## ADR-015: Phase 3 Simulator Timing, Cancellation Window & Cookie CSRF Protection
- **Status**: Accepted
- **Decisions**:
  - **Lifecycle simulator timing**: `ORDER_STAGE_INTERVAL_SECONDS=30` (configurable) drives deterministic transitions `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` from persisted `orders.placed_at` with `UNIQUE (order_id, to_status)` + `ON CONFLICT DO NOTHING`.
  - **Conservative cancellation policy**: Cancellation is permitted only in `PLACED` or `ACCEPTED` (after advancing the simulator to current time); `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, and `CANCELLED` return `409 CANCELLATION_NOT_ALLOWED`.
  - **Cookie CSRF mitigation**: Cookie-authenticated `/api/auth/{refresh,logout}` requests (when no explicit JSON `refresh_token` is supplied) validate `Origin`/`Referer` against `CORS_ORIGINS` and the request host (`403 CSRF_ORIGIN_DENIED`), complementing `SameSite=Lax` + `HttpOnly`.

## ADR-016: Phase 4 Stateless Streamable HTTP `/mcp` & Persisted High-Value Challenge
- **Status**: Accepted
- **Decisions**:
  - **Official SDK & Stateless Streamable HTTP**: Use `mcp==2.4.0` (`MCPServer.streamable_http_app(streamable_http_path="/mcp", stateless_http=True)`) mounted at `/` with `MCPBearerAuthMiddleware` so `/mcp` handles Streamable HTTP directly without redirects or sticky-session coupling, and runs synchronous SQLAlchemy services in worker threads (`asyncio.to_thread`) with per-call sessions.
  - **Persisted High-Value Challenge (`> ₹2,000`)**: On `mcp:external` `place_order`, if `high_value_challenge_issued_at` is `NULL`, the server issues and persists `high_value_challenge_id` + `high_value_challenge_issued_at` on `confirmations` and rejects with `409 HIGH_VALUE_CONFIRMATION_REQUIRED` even if `acknowledge_high_value=true` was passed on the initial call. Only a subsequent call after challenge issuance can place the order. The external MCP host remains responsible for obtaining genuine human consent.
  - **Monotonic Cart Constraints**: `cart_service._merge_constraints` allows tightening (`<=` budget/ETA/max_spice, `>=` min_spice/diet strictness, union of allergens) and rejects silent relaxation (`422 CONSTRAINT_RELAXATION_FORBIDDEN`). Only trusted `user:web` (`DELETE /api/cart/constraints`) can reset constraints.

## ADR-017: Phase 5 Gemini 3.5 Flash-Lite, MCP Tool Policy & Trusted Approval Boundary
- **Status**: Accepted
- **Decisions**:
  - **Model selection**: Live verification showed `gemini-2.5-flash` returning `404` for new accounts and `gemini-3.5-flash` returning `503` under load; `gemini-3.5-flash-lite` (`google-genai==3.12.0`) is configured as default (`GEMINI_MODEL=gemini-3.5-flash-lite`) with `thought_signature` preserved across multi-turn function calls.
  - **Internal Agent Tool Policy**: `place_order` is excluded from the LLM tool registry (`INTERNAL_LLM_BLOCKED_TOOLS`) and blocked on `agent:internal` in `/mcp` (`403 AGENT_PLACEMENT_FORBIDDEN`). `cancel_order` and `clear_cart` are exposed only when server-side `intent.py` verifies explicit destructive user intent and mints `dops` in the short-lived `agent:internal` JWT.
  - **Persistent Conversational Constraints**: `chat_sessions.context_json["active_constraints"]` persists hard constraints independently of the cart (surviving `clear_cart` and cart rebuilds) and `tool_policy.py` re-applies them before every MCP tool call.
  - **Trusted Placement Exception**: Final order placement happens strictly through `user:web` trusted endpoints (`/api/genie/sessions/{id}/approve` and `.../approve-high-value`, or deterministic server-side `"yes"` handling) calling `order_service.place_order(..., channel="web_trusted")`.
- **ADR-013 — Browser Authentication & Offline-Safe Font Strategy (Phase 7)**:
  - **Access Token in Memory + HttpOnly Refresh Cookie**: The Next.js frontend never stores JWTs or refresh tokens in `localStorage` or `sessionStorage`. Access tokens live strictly in module memory (`src/lib/api.ts`) while long-lived refresh tokens stay in the backend's `HttpOnly`, `SameSite=Lax` cookie (`path="/api/auth"`). A single-flight `refreshCookieSession()` promise prevents concurrent refresh-rotation storms.
  - **System/Local Sans Font Stack**: Removed `next/font/google` external network fetches during `next build` so Docker and CI builds remain deterministic and airgap-safe.
  - **Interim Order Tracking Polling**: `orders/[id]/page.tsx` polls `GET /api/orders/{id}` every 8 seconds for non-terminal orders as an interim Phase 7 mechanism until Phase 8 implements live pushed SSE order tracking (G3).
- **ADR-014 — G2 Preference Memory & G3 Live Order SSE (Phase 8)**:
  - **Persisted `user_preferences` Table with `reset_at` Semantics**: Rather than re-scanning without reset state or mutating historical `orders`, `user_preferences` (`0004_phase8_user_preferences`) stores `personalization_enabled` and `reset_at`. Deterministic aggregation in `preference_service.py` reads only `DELIVERED` orders with `placed_at > reset_at`, preserving historical orders intact while ensuring resets never reconstruct pre-reset preferences.
  - **Strict Safety Precedence**: Hard SQL filters (`diet`, `jain_only`, `exclude_allergens`, `is_open`, `max_price_paise`, `max_eta_minutes`, explicit `cuisine`) run first; G2 preference boosts (`+0.25` cuisine, `+0.20` dish, `+0.10` spice) apply only as bounded tie-breakers on eligible results.
  - **Short-Lived Sessions for Background Lifecycle & SSE**: Both `_order_lifecycle_worker` (`main.py` lifespan) and `GET /api/orders/{order_id}/events` open and close short-lived SQLAlchemy sessions per tick/poll instead of holding DB transactions open across `asyncio.sleep`, with `Last-Event-ID` cursor replay and `OrderEvent` deduplication.
- **ADR-015 — Same-Origin Next.js API Proxy & Production `$PORT` Binding (Phase 9)**:
  - **Same-Origin `/api/[...path]` Route Handler**: To avoid cross-site `SameSite=Lax` refresh-cookie blocks between separate Vercel and Render domains without weakening CSRF or storing tokens in `localStorage`, `frontend/src/app/api/[...path]/route.ts` (`runtime="nodejs"`, `maxDuration=300`) forwards REST and SSE requests to `BACKEND_INTERNAL_URL` and preserves `Set-Cookie` headers on the Vercel origin.
  - **Dynamic `$PORT` Binding**: `backend/Dockerfile` binds Uvicorn to `${PORT:-8000}` with `--proxy-headers`, and `Settings.enforce_production_safety` binds `agent_mcp_base_url` to `http://127.0.0.1:{PORT}` when `PORT` is set unless overridden.
- **ADR-016 — Final Production Hosting Stack & Neon Pool Limits (Phase 9A)**:
  - **Approved Stack**: GitHub (public repo) + Vercel (`frontend/`) + Render (`backend/Dockerfile`) + Neon (PostgreSQL 16) + Google Gemini. Firebase Hosting/App Hosting/Auth/Firestore are explicitly cancelled and excluded.
  - **Neon Free-Tier Pool & Proxy Cache Hardening**: Configured `pool_size=5, max_overflow=5, pool_recycle=300` in `backend/app/db/session.py` and `Cache-Control: no-store` fallback in `frontend/src/app/api/[...path]/route.ts`.
  - **Phase 9B Eval Rate Limit & Proxy Cache Hardening**: Added `EVAL_RATE_LIMIT_MAX_ATTEMPTS=120` / `EVAL_RATE_LIMIT_WINDOW_SECONDS=60` in-process sliding-window rate limiting on `POST /api/eval/token` (documented in-memory single-instance limitation, preserving 40-intent and 15-task evaluation traffic), and forced `Cache-Control: no-store` on authenticated/`Set-Cookie`/SSE/mutating proxy responses. Neon `twiggy-genie-prod` (`aws-ap-southeast-1`, Free, PostgreSQL 16, `production` branch, `twiggy_genie`) initialized cleanly via direct SSL endpoint.
  - **Phase 9C Neon Pooler & Render Proxy Posture**: Added `"prepare_threshold": None` in `backend/app/db/session.py` to prevent `psycopg3` prepared-statement errors against Neon PgBouncer transaction pooling. Retained `FORWARDED_ALLOW_IPS=127.0.0.1` on `https://twiggy-genie-backend-jtw8.onrender.com` (never `*`) until Render reverse-proxy source CIDRs are explicitly verified.
  - **Phase 9D/9E Same-Origin Production Topology**: Confirmed `https://twiggy-genie-tau-sable.vercel.app` proxies browser `/api/*` requests server-side to `BACKEND_INTERNAL_URL=https://twiggy-genie-backend-jtw8.onrender.com` with `NEXT_PUBLIC_API_BASE_URL` unset, preserving `HttpOnly; Secure; SameSite=Lax` cookies and SSE streaming without exposing backend origins or secrets to client bundles.
  - **Phase 9E `search_dishes` `max_eta_minutes` Fix**: Added `max_eta_minutes` filtering to `catalogue_service.search_dishes`, `mcp_server/server.py:search_dishes`, and `tool_policy.py` after production verification showed the flagship Bengaluru 30-minute query had 3 feasible dishes (`D0618`, `D2114`, `D2707`) but `search_dishes` previously returned infeasible `ETA > 30` dishes, causing retry loops to hit `AGENT_MAX_ITERATIONS=8`.
