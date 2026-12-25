# Twiggy Genie — Technical Walkthrough & Interview Preparation

## 1. Architecture Choice
- **Modular Monolith**: `Next.js 15 (Vercel)` → `Same-Origin /api/[...path] Proxy` → `FastAPI + Official MCP Python SDK (Render)` → `Neon PostgreSQL 16` + `Google Gemini (gemini-3.5-flash-lite)`.
- **Single Source of Truth**: Both REST endpoints and `/mcp` tools delegate to shared domain services (`catalogue_service`, `cart_service`, `order_service`, `preference_service`, `eta_service`) and `guardrails/`.
- **No Agent Bypass**: The internal Genie orchestrator connects to `/mcp` over HTTP with an `agent:internal` JWT—exercising the exact same MCP protocol surface as external clients.

## 2. Authentication & Production Cold-Start Recovery
- Access tokens live **strictly in memory**; long-lived refresh tokens live **strictly in `HttpOnly; Secure; SameSite=Lax` cookies** scoped to `Path=/api/auth` with rotation, reuse-family revocation, and CSRF `Origin`/`Referer` checks.
- **Production Login Root Cause**: Render Free tier spins down after 15m idle, returning `502 (x-render-routing: no-deploy)` or taking `32s+` to boot—exceeding the previous `30s` client timeout. Fixed via `65s` auth timeouts, automatic `502/503/504` cold-start retries with a visible wake-up banner, and JSON `503` handling in `/api/[...path]`.

## 3. Production Database (Neon PostgreSQL 16)
- Direct SSL endpoint (`sslmode=require`) for Alembic migrations (`0004_phase8_user_preferences`) and idempotent seeding (`120` restaurants, `3,000` dishes).
- Pooled PgBouncer endpoint (`-pooler`) for Render runtime with `pool_size=5, max_overflow=5, pool_recycle=300`, `pool_pre_ping=True`, and `"prepare_threshold": None` (preventing `psycopg3` prepared-statement errors under transaction pooling).

## 4. MCP Authentication & Dual-Channel Authorization
- `MCPBearerAuthMiddleware` validates JWT signature, `HS256`, `exp`, `iss`, `aud`, `sub`, active user status, and scope (`mcp:external` or `agent:internal`).
- `agent:internal` is blocked from calling `place_order` directly; web orders require trusted first-party approval endpoints (`/api/orders/confirmations/{id}/approve` or `/api/genie/sessions/{id}/approve`), with a mandatory second approval step above `₹2,000` (`200,000` paise).

## 5. Hybrid NLP, NLU, Context & Tool Selection
- Deterministic `extract_turn_intent()` (`backend/app/agent/intent.py`) handles English, Hindi, Hinglish, Telugu, and Telugu-English: spoken numbers (`three hundred`, `do`, `rendu`, `half an hour`), budget vs ETA disambiguation, allergen extraction, negated destructive/order guards, and read-only navigation (`ui_action`).
- `merge_session_constraints()` (`backend/app/agent/context.py`) persists active constraints independently of the cart and monotonically tightens them (never silently relaxes).
- **Genuine Evaluation Failure & Fix**: In Phase 9E, the flagship Bengaluru 30-minute query hit `AGENT_MAX_ITERATIONS=8` because `search_dishes` lacked `max_eta_minutes` filtering even though 3 feasible dishes (`D0618`, `D2114`, `D2707`) existed. Adding `max_eta_minutes` filtering to `catalogue_service.search_dishes`, `mcp_server/server.py`, and `tool_policy.py` resolved it (`62/62` backend pytest passing).

## 6. Global Assistant, "Hey Genie" Voice & Animated Character
- **Unified Assistant**: `GlobalGenieProvider` + `FloatingGenieAssistant` persist across routes without any manual voice/chat mode switch.
- **Typed Action Registry**: `validateUIAction()` restricts navigation to allowlisted app routes (`/`, `/restaurants`, `/genie`, `/orders`, `/profile`, `/login`, `/register`)—never arbitrary URLs or DOM selectors.
- **Voice & Character**: Web `SpeechRecognition` detects `"Hey Genie"` (with bounded restarts and `speechSynthesis` feedback prevention), `speechSynthesis` events drive approximate mouth animation on the original 2.5D layered SVG `GenieCharacter`, and `prefers-reduced-motion` is respected.

## 7. Known Trade-offs & Limitations
- Render Free tier (`512 MB` RAM, 15m idle spin-down) and in-memory per-process rate limiting (`FORWARDED_ALLOW_IPS=127.0.0.1` until Render proxy CIDRs are verified).
- Browser wake-word recognition depends on Chrome/Edge `SpeechRecognition` support and online browser speech services; text commands always work as a full fallback.
