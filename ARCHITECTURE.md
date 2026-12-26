# Twiggy Genie — Technical Architecture

## System Overview

Twiggy Genie is a modular monolith structured around strict layer separation:

- **Presentation (`frontend/`)**: Next.js 15 App Router application serving the landing page, restaurant catalogue, interactive map address picker, dedicated Genie Chat, floating voice assistant, and live order tracker.
- **Same-Origin API Proxy (`frontend/src/app/api/[...path]/route.ts`)**: Forwards browser `/api/*` requests to the fixed `BACKEND_API_ORIGIN`, stripping hop-by-hop headers, forwarding `Cookie`/`Set-Cookie` for HttpOnly refresh tokens, disabling caching on authenticated responses, and streaming SSE responses.
- **API, Auth & MCP Interface (`backend/app/api/`, `backend/app/mcp_server/`)**: FastAPI REST routes and an authenticated Streamable HTTP MCP server (`/mcp`) backed by shared domain services.
- **Agent Orchestrator (`backend/app/agent/`)**: Deterministic NLU, provider router (Groq primary → Gemini secondary → deterministic MCP fallback), tool policy hardening, and internal MCP client (`agent:internal` scope).
- **Domain Services & Repositories (`backend/app/services/`, `backend/app/repositories/`)**: Authoritative business logic, Haversine distance/ETA, dietary/allergen guardrails, confirmation snapshots, and PostgreSQL 16 persistence.

---

## Architecture Diagram

```mermaid
flowchart LR
    Browser["Customer Browser (Voice / Text / Map)"] --> NextJS["Next.js 15 Frontend"]
    NextJS --> Proxy["Vercel /api/[...path] Proxy"]
    Proxy --> FastAPI["FastAPI Backend"]
    ExtMCP["External MCP Clients"] -->|"Bearer mcp:external"| MCP["/mcp Streamable HTTP Server"]

    subgraph Backend["FastAPI Modular Monolith"]
        FastAPI --> Auth["Auth & JWT Service (Argon2id)"]
        FastAPI --> Commerce["Commerce & Guardrail Services"]
        FastAPI --> Orch["Agent Orchestrator"]
        Orch -->|"Bearer agent:internal"| MCP
        MCP --> Commerce
        Commerce --> DB[("PostgreSQL 16")]
        Sim["Order Lifecycle Simulator"] --> DB
        FastAPI -->|"SSE + Last-Event-ID"| Proxy
    end

    Orch -->|"Primary LLM"| Groq["Groq (openai/gpt-oss-20b)"]
    Orch -->|"Secondary LLM"| Gemini["Gemini (gemini-3.5-flash-lite)"]
    FastAPI -->|"Whisper STT"| Whisper["Groq Whisper (whisper-large-v3-turbo)"]
```

---

## Backend Module Architecture

| Path | Responsibility |
|---|---|
| `backend/app/main.py` | FastAPI lifespan, CORS, MCP session manager mount (`/mcp`), lifecycle simulator startup |
| `backend/app/core/config.py` | Pydantic Settings validation, production secret/DB/threshold guards |
| `backend/app/core/security.py` | Argon2id password hashing, HS256 JWT minting/verification, scope enforcement |
| `backend/app/api/` | `health.py`, `auth.py`, `profile.py`, `addresses.py`, `catalogue.py`, `cart.py`, `orders.py`, `genie.py`, `eval.py` |
| `backend/app/mcp_server/server.py` | 14 `@mcp.tool` handlers delegating directly to domain services |
| `backend/app/agent/intent.py` | Deterministic English/phonetic NLU, budget/ETA/spice/allergen extraction, safety gates |
| `backend/app/agent/orchestrator.py` | Multi-provider routing, tool subset selection, compaction, deterministic MCP fallback |
| `backend/app/agent/tool_policy.py` | Scope-based tool filtering (`agent:internal` vs `mcp:external`) and argument hardening |
| `backend/app/agent/providers/` | `groq.py` (Chat + Whisper + cooldowns), `gemini.py` (Gen AI + cooldowns), `deterministic_test.py` |
| `backend/app/services/` | `auth_service.py`, `catalogue_service.py`, `cart_service.py`, `order_service.py`, `lifecycle_service.py`, `preference_service.py`, `guardrails.py` |
| `backend/app/models/` | SQLAlchemy 2.0 ORM models (`user.py`, `catalogue.py`, `cart.py`, `order.py`, `chat.py`, `preference.py`, `system.py`) |

---

## Database Model

Managed via Alembic migrations (`0001_initial_schema` through `0004_phase8_user_preferences`):

```mermaid
erDiagram
    users ||--o{ refresh_tokens : has
    users ||--o{ addresses : owns
    users ||--o{ carts : owns
    users ||--o{ orders : places
    users ||--o{ confirmations : receives
    users ||--o{ chat_sessions : owns
    users ||--o{ user_preferences : learns
    users ||--o{ idempotency_keys : scopes
    users ||--o{ audit_logs : records

    restaurants ||--o{ dishes : serves
    restaurants ||--o{ carts : scopes
    restaurants ||--o{ orders : fulfills

    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : references
    carts ||--o{ confirmations : snapshots
    addresses ||--o{ confirmations : snapshots

    orders ||--o{ order_items : contains
    orders ||--o{ order_events : emits
    chat_sessions ||--o{ chat_messages : stores
```

### Key Integrity Constraints

- **User Ownership**: All `addresses`, `carts`, `confirmations`, `orders`, `chat_sessions`, `user_preferences`, and `idempotency_keys` filter strictly by `authenticated_user.id`.
- **Single Active Cart & Default Address**: Partial unique indexes ensure at most one `ACTIVE` cart and one default active address per user.
- **Cart & Address Versioning**: Any cart item/constraint mutation increments `carts.version`; editing an address increments `addresses.version` without mutating historical order snapshots.
- **Confirmation Snapshots**: `confirmations` binds `user_id`, `cart_id`, `cart_version`, `profile_version`, `address_id`, `address_version`, `constraints_snapshot_json`, canonical items/prices, `total_paise`, and a SHA-256 payload digest.
- **Atomic Idempotency**: `idempotency_keys` is scoped by `(user_id, operation, key)` and `confirmations` is consumed with `SELECT ... FOR UPDATE`.

---

## Authentication & Authorization Architecture

- **Password Hashing**: Argon2id via `argon2-cffi`.
- **JWT Scopes (Server-Controlled)**:
  - `user:web`: Issued on manual login; grants access to REST endpoints and trusted order-approval endpoints.
  - `mcp:external`: Issued by `POST /api/eval/token` for external MCP clients; isolated from user account management and web-only approval routes.
  - `agent:internal`: Short-lived token minted per Genie turn for internal `/mcp` calls; blocked from placing orders autonomously.
- **Refresh Cookies**: Long-lived refresh tokens are stored in `HttpOnly`, `SameSite` cookies with rotation, reuse detection, and origin/CSRF checks on refresh and logout.

---

## MCP Architecture

The remote MCP endpoint (`/mcp`) uses the official MCP Python SDK (`mcp==2.4.0`) with Streamable HTTP transport (`stateless_http=True` for multi-worker/restart resilience) and Bearer JWT middleware. Genie connects to `/mcp` via `GenieMCPClient` over localhost HTTP so it invokes the exact same 14 tools and service-layer guardrails exposed to external clients.

---

## Agent Orchestration & Failover

1. **Deterministic Short-Circuits**: Greetings, idle/goodbye commands, acknowledgements (`"Yeah"`, `"Wait"`), and validated navigation commands execute deterministically without invoking an LLM.
2. **Primary Provider (`GroqProvider`)**: Uses `openai/gpt-oss-20b` (with automatic `404` fallback to `openai/gpt-oss-120b`) when `GROQ_API_KEY` is configured and not in cooldown.
3. **Secondary Provider (`GeminiProvider`)**: Uses `gemini-3.5-flash-lite` (`HttpRetryOptions(attempts=1)`) when Groq is unavailable/cooled down and Gemini is available.
4. **Deterministic MCP Fallback**: Executes bounded `/mcp` tools (`search_dishes`, `add_to_cart`, `update_cart`, `preview_order`, `view_cart`, `get_order_history`, `get_profile`) when both providers are rate-limited or unavailable.
5. **Token Efficiency & Post-Tool Guard**: Sends intent-specific tool subsets (3–6 tools), caps history to 4 messages, and compacts tool results to 5 items. If a provider hits `429` *after* a mutating tool executed on iteration 0, the orchestrator synthesizes a summary from `recorded_results` instead of re-running mutations.

---

## Voice Architecture

- **Capture & VAD**: `AdaptiveVadTracker` (`frontend/src/lib/vadRecorder.ts`) adapts to room noise floor, requires `>= 420 ms` of voiced speech (subtracting full hangover silence), and encodes 16 kHz mono WAV clips.
- **Transcription**: Browser `SpeechRecognition` (when supported) runs independently of AI quotas; VAD audio clips use `POST /api/genie/transcribe` (Groq `whisper-large-v3-turbo` with `verbose_json` confidence/no-speech/compression filtering, falling back to Gemini if Groq Whisper is unavailable).
- **Echo Prevention & Barge-In**: Combines a `900 ms` post-speech acoustic tail guard (`speechEndedAtRef`) with a word-overlap echo filter against `lastSpokenReplyRef`, while allowing explicit interruption phrases (`"Stop"`, `"Wait"`, `"Cancel"`).
- **Cross-Surface Sync**: `twiggy:genie-turn-complete`, `twiggy:cart-updated`, and `twiggy:preview-updated` events synchronize the floating Genie, dedicated `/genie` chat, and `CartPanel`.

---

## Order Confirmation Sequence

```mermaid
sequenceDiagram
    participant U as Customer
    participant UI as Next.js UI
    participant API as FastAPI + Genie
    participant MCP as /mcp Server
    participant DB as PostgreSQL 16

    U->>UI: "Order one chicken biryani"
    UI->>API: POST /api/genie/sessions/{id}/messages (SSE)
    API->>MCP: search_dishes + add_to_cart (agent:internal)
    MCP->>DB: Validate diet, allergens, open status, budget
    MCP-->>API: Updated Cart (version N)
    U->>UI: "Preview my order"
    API->>MCP: preview_order
    MCP->>DB: Create single-use Confirmation (SHA-256 snapshot)
    API-->>UI: confirmation_required event
    U->>UI: Click "Confirm & Place Order"
    UI->>API: POST /api/genie/sessions/{id}/approve (user:web)
    API->>DB: SELECT ... FOR UPDATE, verify versions & digest, consume confirmation
    DB-->>API: Order PLACED, Cart CONVERTED
    API-->>UI: Navigate to /orders/{order_id}
```

Orders `> ₹2,000` (`> 200,000` paise) enter `AWAITING_SECOND_APPROVAL` after the first click and require a separate second approval POST before `place_order` executes.

---

## Safety & Security

- **Diet & Allergen Hard Blocks**: Enforced in `guardrails.py`, `catalogue_service.py`, `cart_service.py`, and `order_service.py`. Chat requests cannot weaken profile diet or allergens.
- **Three Distinct Budget Concepts**: Separates `users.default_budget_paise`, request-specific `carts.constraints_json`, and the immutable `200,000` paise high-value threshold.
- **Prompt Injection Defense**: `restaurants.description_raw` is preserved untouched in PostgreSQL and excluded from all MCP and LLM response projections; catalogue summaries are generated from structured fields only.
- **Integer Paise Arithmetic**: Zero floating-point math in totals, budgets, or confirmation digests.

---

## Order Lifecycle

- States: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (or `CANCELLED` before `PREPARING`).
- A background simulator (`lifecycle_service.py`) polls persisted `orders.next_transition_at` timestamps so progression survives container restarts.
- `GET /api/orders/{id}/events` streams live updates via SSE and replays missed `order_events` using `Last-Event-ID`.

---

## Deployment & Failure Handling

- **Vercel + Render + Neon**: Same-origin `/api/[...path]` proxy avoids third-party cookie blocking; Render sets `ENVIRONMENT=production`, `MCP_ALLOWED_HOSTS`, `CORS_ORIGINS`, and `--forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}`; Neon uses SSL (`sslmode=require`) and PgBouncer-compatible `prepare_threshold=None`.
- **Failure Handling**: Provider `429`/timeouts trigger bounded cooldowns and failover; stale confirmations return `409 STALE_CONFIRMATION`; duplicate placement requests return the existing order via `idempotency_keys`; SSE clients reconnect with `Last-Event-ID`.

---

## Trade-Offs

- **Modular Monolith vs. Microservices**: Lower operational overhead and strong ACID transactions across carts, confirmations, and orders; trades independent service scaling for simplicity.
- **Free-Tier Providers vs. Paid Burst Capacity**: Keeps hosting and AI costs at zero (`Render Free`, `Vercel Hobby`, `Neon Free`, `Groq/Gemini Free`), at the expense of cold-start latency and per-minute token caps.
