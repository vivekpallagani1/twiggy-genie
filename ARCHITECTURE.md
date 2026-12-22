# ARCHITECTURE.md — Twiggy Genie System Architecture

## 1. Architectural Style

**Modular Monolith** with strict layered separation, backed by **PostgreSQL 16** and a **Next.js (App Router, strict TypeScript)** frontend.

Why a modular monolith?
- Single authoritative database and transaction boundary for cart mutations, confirmation consumption, and order creation.
- Clean module boundaries between REST API, MCP interface, Agent orchestration, Domain Services, Guardrails, and Repositories.
- Simpler to test, debug, deploy (Render + Neon + Vercel), and defend in the technical walkthrough than microservices.
- Note on network path: the Genie agent intentionally uses a real localhost HTTP Streamable MCP client against `/mcp` (adding a small local HTTP hop per tool call) so first-party and external clients exercise the exact same authenticated MCP boundary.

## 2. High-Level Component Diagram

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        UI["Genie Web App (Next.js + Tailwind + shadcn/ui)"]
        EXT["External MCP Clients (Claude Desktop / Cursor / MCP Inspector / Evaluator)"]
    end

    subgraph Backend["FastAPI Modular Monolith (Python 3.12)"]
        REST["REST API Layer (/health, /ready, /api/auth, /api/profile, /api/restaurants, /api/cart, /api/orders, /api/chat, /api/eval/token)"]
        MCP["MCP Server Layer (/mcp, Streamable HTTP, Official MCP Python SDK)"]
        AGENT["Genie Agent Orchestrator (google-genai SDK / Bounded Loop)"]
        MCPCLIENT["Internal MCP Client (Streamable HTTP + agent:internal JWT)"]

        subgraph Core["Authoritative Domain Core"]
            SVC["Domain Services (Auth, Profile, Catalogue, ETA, Cart, Order, LifecycleSimulator, Chat, Audit)"]
            GUARD["Deterministic Guardrails (Diet, Allergen, Budget, ClosedRestaurant, HighValue>₹2000, ConfirmationBinding, AllowlistProjection)"]
            REPO["Repositories (SQLAlchemy 2)"]
        end
    end

    DB[("PostgreSQL 16 (Local Docker / Neon prod)")]
    LLM["Gemini Flash API (configurable, free quota)"]

    UI -- "HTTPS JSON + SSE (user JWT)" --> REST
    EXT -- "Streamable HTTP + Bearer JWT (mcp:external)" --> MCP
    REST --> SVC
    REST --> AGENT
    AGENT --> LLM
    AGENT -- "Discovers & calls tools via HTTP" --> MCPCLIENT
    MCPCLIENT -- "Localhost HTTP + Bearer JWT (agent:internal)" --> MCP
    MCP --> SVC
    SVC --> GUARD
    SVC --> REPO
    REPO --> DB
```

### Critical Invariant: Shared Domain Core + Trusted Approval Boundary
- **External MCP clients** (`scope: mcp:external`) hit `/mcp` → `MCP Interface` → `Domain Services` → `Guardrails` → `PostgreSQL`.
- **Genie Web Agent** (`scope: agent:internal`) hits `/api/chat/stream` → `Agent Orchestrator` → `Internal MCP Client` → `/mcp` → `Domain Services` → `Guardrails` → `PostgreSQL`.
- **Trusted User Actions** (Login, Profile Edit, **First Order Approval**, **Second High-Value Approval**) hit `/api/*` directly from the authenticated Web UI (`scope: user:web`) and are **never** exposed as MCP/agent-callable tools.

## 3. Repository Layout

Use `backend/` and `frontend/` exclusively (no competing `apps/` directory):

```text
twiggy-genie/
├── data/                        # Immutable official dataset (DO NOT MODIFY)
├── requirements/                # Official PROBLEM_STATEMENT.md
├── backend/
│   ├── alembic/                 # Database migrations (versions/)
│   ├── app/
│   │   ├── main.py              # FastAPI app (/health, /ready; REST + /mcp in later phases)
│   │   ├── core/                # Config (Pydantic Settings), logging, errors
│   │   ├── db/                  # SQLAlchemy 2 engine, session factory, Base
│   │   ├── models/              # ORM models (15 core tables)
│   │   ├── repositories/        # Focused DB query classes (Phase 2+)
│   │   ├── guardrails/          # Pure deterministic safety checks (Phase 3+)
│   │   ├── services/            # Shared domain services (Phase 2+)
│   │   ├── schemas/             # Pydantic v2 DTOs (Phase 2+)
│   │   ├── api/                 # FastAPI routers (health now; domain routers Phase 2+)
│   │   ├── mcp_server/          # Official MCP Python SDK server (Phase 4)
│   │   ├── agent/               # Bounded orchestration + google-genai adapter (Phase 5)
│   │   └── scripts/             # validate_dataset.py + idempotent seed.py
│   ├── tests/                   # unit/, integration/, db/
│   ├── Dockerfile               # Python 3.12-slim
│   ├── alembic.ini
│   ├── pyproject.toml           # Project metadata + pinned versions
│   └── requirements.txt         # Pinned runtime & test dependencies
├── frontend/
│   ├── src/app/                 # Next.js App Router scaffold (implemented Phase 7)
│   ├── Dockerfile               # Node 20+ placeholder (finalized Phase 7)
│   └── package.json             # Minimal scaffold manifest
├── evals/                       # Phase 6 evaluation harness
├── .github/workflows/           # CI pipeline (expanded in Phase 9)
├── docker-compose.yml           # postgres:16, backend (optional frontend profile)
├── .env.example                 # Safe non-secret template
├── .gitignore                   # Blocks secrets, venvs, build artifacts, caches
└── *.md                         # Persistent project documentation
```

## 4. Database Schema (15 Core Tables)

All monetary columns store **integer paise** (`BIGINT` / `INTEGER`). Original catalogue rupee price is preserved on `dishes.price_rupees`. All timestamps are timezone-aware `TIMESTAMPTZ` in UTC.

```mermaid
erDiagram
    users ||--o{ addresses : has
    users ||--o{ refresh_tokens : has
    users ||--o{ carts : "history (1 ACTIVE)"
    users ||--o{ orders : places
    users ||--o{ confirmations : owns
    users ||--o{ chat_sessions : starts
    users ||--o{ audit_logs : generates
    users ||--o{ idempotency_keys : scopes

    restaurants ||--o{ dishes : serves
    restaurants ||--o{ orders : fulfills

    addresses ||--o{ carts : "selected by"
    addresses ||--o{ confirmations : "bound to"

    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : references
    carts ||--o{ confirmations : snapshots
    carts ||--o| orders : "converted to (UNIQUE)"

    orders ||--o{ order_items : snapshots
    orders ||--o{ order_events : tracks
    confirmations ||--o| orders : authorizes

    chat_sessions ||--o{ chat_messages : stores
```

### Detailed Table Contracts & Constraints

| # | Table | Key Columns, Types & Constraints | Purpose |
|---|-------|----------------------------------|---------|
| 1 | `users` | `id` (UUID PK), `email` (`VARCHAR(320)` UNIQUE NOT NULL), `password_hash` (TEXT NOT NULL — Argon2id), `full_name` (`VARCHAR(200)`), `diet` (`VARCHAR(20)` NOT NULL, `CHECK IN ('veg','jain','eggetarian','nonveg')`), `allergens` (`JSONB` NOT NULL default `[]`), `default_budget_paise` (`INTEGER` NULL, `CHECK >= 0`), `city` (`VARCHAR(80)` NULL), `profile_version` (`INTEGER` NOT NULL default 1, `CHECK >= 1`), `is_eval_user` (`BOOLEAN` NOT NULL default false), `is_active` (`BOOLEAN` NOT NULL default true), `created_at`, `updated_at` | User identity, dietary profile, versioned for confirmation binding |
| 2 | `addresses` | `id` (UUID PK), `user_id` (FK `users.id` CASCADE, INDEX), `label` (`VARCHAR(80)`), `address_line` (TEXT NOT NULL), `city` (`VARCHAR(80)` NOT NULL), `lat` (`DOUBLE PRECISION` NOT NULL), `lng` (`DOUBLE PRECISION` NOT NULL), `is_default` (`BOOLEAN` NOT NULL default false), `version` (`INTEGER` NOT NULL default 1, `CHECK >= 1` — incremented on in-place edit), `deleted_at` (`TIMESTAMPTZ` NULL — soft-delete when referenced by confirmations), `created_at`, `updated_at`; **partial UNIQUE** `(user_id) WHERE is_default = true` | Delivery addresses; in-place edits bump `version` to invalidate bound confirmations |
| 3 | `refresh_tokens` | `id` (UUID PK), `user_id` (FK `users.id` CASCADE, INDEX), `family_id` (UUID NOT NULL, INDEX), `token_hash` (`CHAR(64)` UNIQUE NOT NULL — SHA-256), `expires_at` (`TIMESTAMPTZ` NOT NULL), `revoked_at` (`TIMESTAMPTZ` NULL), `replaced_by_id` (FK `refresh_tokens.id` SET NULL), `created_at` | Rotating opaque refresh tokens stored hashed only with family-level reuse revocation |
| 4 | `restaurants` | `id` (`VARCHAR(10)` PK — e.g. `R001`), `name` (`VARCHAR(200)` NOT NULL), `city` (`VARCHAR(80)` NOT NULL, INDEX), `cuisine` (`VARCHAR(80)` NOT NULL, INDEX), `description_raw` (TEXT NOT NULL — **exact original unmodified text**), `lat` (`DOUBLE PRECISION` NOT NULL), `lng` (`DOUBLE PRECISION` NOT NULL), `rating` (`NUMERIC(2,1)` NOT NULL, `CHECK BETWEEN 1.0 AND 5.0`), `open_hours` (`VARCHAR(32)` NOT NULL), `is_open` (`BOOLEAN` NOT NULL, INDEX), `price_band` (`SMALLINT` NOT NULL, `CHECK BETWEEN 1 AND 4`), `has_suspected_injection` (`BOOLEAN` NOT NULL default false — secondary audit flag), `created_at`, `updated_at` | Authoritative restaurant catalogue preserving original IDs and raw descriptions |
| 5 | `dishes` | `id` (`VARCHAR(10)` PK — e.g. `D0001`), `restaurant_id` (FK `restaurants.id` RESTRICT, INDEX), `name` (`VARCHAR(200)` NOT NULL, INDEX), `veg_type` (`VARCHAR(10)` NOT NULL, `CHECK IN ('veg','egg','nonveg')`, INDEX), `jain_friendly` (`BOOLEAN` NOT NULL, INDEX), `spice_level` (`SMALLINT` NOT NULL, `CHECK BETWEEN 0 AND 5`), `allergens` (`JSONB` NOT NULL default `[]`, GIN index), `price_rupees` (`INTEGER` NOT NULL, `CHECK > 0`), `price_paise` (`INTEGER` NOT NULL, `CHECK (price_paise = price_rupees * 100)`), `prep_minutes` (`SMALLINT` NOT NULL, `CHECK > 0`), `rating` (`NUMERIC(2,1)` NOT NULL, `CHECK BETWEEN 1.0 AND 5.0`), `created_at`, `updated_at` | Authoritative menu catalogue preserving original IDs, duplicate names, spice `0–5`, and integer paise |
| 6 | `carts` | `id` (UUID PK), `user_id` (FK `users.id` CASCADE, INDEX — **NO unconditional UNIQUE**), `restaurant_id` (FK `restaurants.id` RESTRICT NULL), `address_id` (FK `addresses.id` SET NULL NULL), `status` (`VARCHAR(20)` NOT NULL default `'ACTIVE'`, `CHECK IN ('ACTIVE','CONVERTED','CLEARED')`), `version` (`INTEGER` NOT NULL default 1, `CHECK >= 1`), `constraints_json` (`JSONB` NOT NULL default `{}` — stores explicit request-specific `max_total_paise`, `max_eta_minutes`, `requested_diet`, `extra_allergens`, `min_spice_level`, `max_spice_level`, `food_requirements`), `created_at`, `updated_at`; **partial UNIQUE** `(user_id) WHERE status = 'ACTIVE'` | Multiple historical carts allowed; **at most one `ACTIVE` cart per user** |
| 7 | `cart_items` | `id` (UUID PK), `cart_id` (FK `carts.id` CASCADE, INDEX), `dish_id` (FK `dishes.id` RESTRICT, INDEX), `quantity` (`INTEGER` NOT NULL, `CHECK BETWEEN 1 AND 50`), `unit_price_paise` (`INTEGER` NOT NULL, `CHECK > 0`), `created_at`, `updated_at`; **UNIQUE** `(cart_id, dish_id)` | Line items referenced strictly by `dish_id` |
| 8 | `confirmations` | `id` (`VARCHAR(64)` PK — secure random e.g. `cnf_<urlsafe>`), `user_id` (FK `users.id` CASCADE, INDEX), `cart_id` (FK `carts.id` RESTRICT, INDEX), `cart_version` (`INTEGER` NOT NULL), `profile_version` (`INTEGER` NOT NULL), `address_id` (FK `addresses.id` RESTRICT), `address_version` (`INTEGER` NOT NULL), `restaurant_id` (FK `restaurants.id` RESTRICT), `address_snapshot_json` (`JSONB` NOT NULL — full delivery address fields), `constraints_snapshot_json` (`JSONB` NOT NULL — bound cart constraints), `snapshot_json` (`JSONB` NOT NULL — exact items/quantities/prices/ETA), `payload_hash` (`CHAR(64)` NOT NULL — SHA-256), `subtotal_paise` (`INTEGER` NOT NULL, `CHECK >= 0`), `delivery_fee_paise` (`INTEGER` NOT NULL default 0, `CHECK >= 0`), `tax_paise` (`INTEGER` NOT NULL default 0, `CHECK >= 0`), `total_paise` (`INTEGER` NOT NULL, `CHECK (total_paise = subtotal_paise + delivery_fee_paise + tax_paise)`), `requires_high_value_confirm` (`BOOLEAN` NOT NULL), `first_approval_status` (`VARCHAR(20)` NOT NULL default `'PENDING'`, `CHECK IN ('PENDING','APPROVED','REJECTED')`), `first_approved_at` (`TIMESTAMPTZ` NULL), `first_approval_source` (`VARCHAR(40)` NULL), `second_approval_status` (`VARCHAR(20)` NOT NULL default `'NOT_REQUIRED'`, `CHECK IN ('NOT_REQUIRED','PENDING','APPROVED','REJECTED')`), `second_approved_at` (`TIMESTAMPTZ` NULL), `second_approval_source` (`VARCHAR(40)` NULL), `status` (`VARCHAR(20)` NOT NULL default `'PENDING'`, `CHECK IN ('PENDING','CONSUMED','INVALIDATED','EXPIRED')`), `expires_at` (`TIMESTAMPTZ` NOT NULL), `consumed_at` (`TIMESTAMPTZ` NULL), `created_at` | Cryptographically bound preview → approval → atomic consumption record |
| 9 | `orders` | `id` (`VARCHAR(40)` PK), `user_id` (FK `users.id` RESTRICT, INDEX), `cart_id` (FK `carts.id` RESTRICT **UNIQUE** NOT NULL — prevents duplicate cart conversion), `restaurant_id` (FK `restaurants.id` RESTRICT, INDEX), `restaurant_name_snapshot` (`VARCHAR(200)` NOT NULL), `confirmation_id` (FK `confirmations.id` RESTRICT **UNIQUE** NOT NULL), `address_snapshot_json` (`JSONB` NOT NULL), `status` (`VARCHAR(24)` NOT NULL, `CHECK IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')`, INDEX), `subtotal_paise` (`INTEGER` NOT NULL, `CHECK >= 0`), `delivery_fee_paise` (`INTEGER` NOT NULL default 0, `CHECK >= 0`), `tax_paise` (`INTEGER` NOT NULL default 0, `CHECK >= 0`), `total_paise` (`INTEGER` NOT NULL, `CHECK (total_paise = subtotal_paise + delivery_fee_paise + tax_paise)`), `eta_minutes` (`SMALLINT` NOT NULL, `CHECK > 0`), `prep_minutes` (`SMALLINT` NOT NULL, `CHECK > 0`), `travel_minutes` (`SMALLINT` NOT NULL, `CHECK > 0`), `distance_km` (`NUMERIC(6,2)` NOT NULL, `CHECK >= 0`), `cancellation_reason` (TEXT NULL), `placed_at` (`TIMESTAMPTZ` NOT NULL), `status_updated_at` (`TIMESTAMPTZ` NOT NULL), `updated_at` | Historical order snapshot with 1:1 cart & confirmation conversion guard |
| 10 | `order_items` | `id` (UUID PK), `order_id` (FK `orders.id` CASCADE, INDEX), `dish_id` (FK `dishes.id` RESTRICT), `dish_name_snapshot` (`VARCHAR(200)` NOT NULL), `veg_type_snapshot` (`VARCHAR(10)` NOT NULL, `CHECK IN ('veg','egg','nonveg')`), `jain_friendly_snapshot` (`BOOLEAN` NOT NULL), `spice_level_snapshot` (`SMALLINT` NOT NULL, `CHECK BETWEEN 0 AND 5`), `prep_minutes_snapshot` (`SMALLINT` NOT NULL, `CHECK > 0`), `allergens_snapshot` (`JSONB` NOT NULL default `[]`), `quantity` (`INTEGER` NOT NULL, `CHECK BETWEEN 1 AND 50`), `unit_price_paise` (`INTEGER` NOT NULL, `CHECK > 0`), `line_total_paise` (`INTEGER` NOT NULL, `CHECK (line_total_paise = unit_price_paise * quantity)`) | Exact immutable dish snapshot at order time |
| 11 | `order_events` | `id` (UUID PK), `order_id` (FK `orders.id` CASCADE, INDEX), `from_status` (`VARCHAR(24)` NULL), `to_status` (`VARCHAR(24)` NOT NULL, `CHECK IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')`), `actor` (`VARCHAR(32)` NOT NULL), `note` (TEXT NULL), `created_at`; **UNIQUE** `(order_id, to_status)` | Append-only, duplicate-proof lifecycle event log & restart-safe SSE source |
| 12 | `chat_sessions` | `id` (UUID PK), `user_id` (FK `users.id` CASCADE, INDEX), `title` (`VARCHAR(200)` NULL), `context_json` (`JSONB` NOT NULL default `{}` — pending clarification, current constraints, selected dishes, pending confirmation ID/state), `created_at`, `updated_at` | Multi-turn conversation threads with structured agent state |
| 13 | `chat_messages` | `id` (UUID PK), `session_id` (FK `chat_sessions.id` CASCADE, INDEX), `role` (`VARCHAR(20)` NOT NULL, `CHECK IN ('user','assistant','tool')`), `content` (TEXT NOT NULL), `tool_calls_json` (`JSONB` NULL), `tool_results_json` (`JSONB` NULL), `metadata_json` (`JSONB` NULL — tokens, latency, estimated cost), `created_at` | Persistent chat messages & visible tool traces |
| 14 | `audit_logs` | `id` (UUID PK), `user_id` (FK `users.id` SET NULL, INDEX), `action` (`VARCHAR(80)` NOT NULL, INDEX), `channel` (`VARCHAR(24)` NOT NULL), `resource_type` (`VARCHAR(40)` NULL), `resource_id` (`VARCHAR(64)` NULL), `outcome` (`VARCHAR(16)` NOT NULL, `CHECK IN ('ALLOW','DENY','INFO')`), `detail_json` (`JSONB` NOT NULL default `{}`), `created_at` | Security, guardrail, and injection audit log (no secrets) |
| 15 | `idempotency_keys` | `id` (UUID PK), `user_id` (FK `users.id` CASCADE), `operation` (`VARCHAR(64)` NOT NULL), `key` (`VARCHAR(128)` NOT NULL), `request_hash` (`CHAR(64)` NOT NULL), `status_code` (`SMALLINT` NOT NULL), `response_json` (`JSONB` NOT NULL), `created_at`, `expires_at`; **UNIQUE** `(user_id, operation, key)` | Per-user, per-operation replay protection |

## 5. Authorization & Confirmation Sequence (Dual-Channel Security)

### Token Scopes (Server-Signed JWT Claims)
| Scope | Issued By | Allowed Actions | Forbidden Actions |
|-------|-----------|-----------------|-------------------|
| `mcp:external` | `POST /api/eval/token` or user-issued MCP token endpoint | All 8 `/mcp` tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) | Trusted Web UI approval endpoints |
| `agent:internal` | Backend orchestrator when calling `/mcp` on behalf of a logged-in web user | Discovery, cart, preview, track, cancel via `/mcp` | **`place_order` on `/mcp` is DENIED** (`403 AGENT_PLACEMENT_FORBIDDEN`), and Web UI approval endpoints are never callable as tools |
| `user:web` | `POST /api/auth/login` / `register` / `refresh` | All user REST endpoints including **explicit approval endpoints** (`POST /api/orders/confirmations/{id}/approve`, `.../approve-high-value`) | Cannot bypass confirmation binding |

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant UI as Next.js UI
    participant REST as FastAPI REST (/api)
    participant Agent as Genie Agent Orchestrator
    participant MCP as MCP Server (/mcp)
    participant DB as PostgreSQL 16

    Note over User,DB: Path A — First-Party Genie Web App (Trusted Interactive Consent)
    User->>UI: "Order something spicy under ₹300"
    UI->>REST: POST /api/chat/stream (scope: user:web)
    REST->>Agent: Run bounded loop
    Agent->>MCP: search_restaurants / get_menu / add_to_cart / preview_order (scope: agent:internal)
    MCP->>DB: Enforce diet/allergens/constraints + save confirmation (PENDING)
    MCP-->>Agent: Structured preview + confirmation_id (allowlisted fields, NO raw description)
    Agent-->>UI: Stream reply + Preview Card (NEVER calls place_order)
    User->>UI: Click "Confirm Order" (Trusted interaction #1)
    UI->>REST: POST /api/orders/confirmations/{id}/approve (scope: user:web)
    REST->>DB: Set first_approved_at, first_approval_source='WEB_UI_TRUSTED'
    alt total_paise > 200000 (High-Value > ₹2,000)
        REST-->>UI: 200 {requires_second_approval: true}
        User->>UI: Click "Yes, Place High-Value Order" (Trusted interaction #2)
        UI->>REST: POST /api/orders/confirmations/{id}/approve-high-value (scope: user:web)
        REST->>DB: Set second_approved_at, second_approval_source='WEB_UI_TRUSTED'
    end
    REST->>DB: Atomic TX: lock confirmation, verify hashes/state/approvals, insert order + event, consume confirmation, mark cart CONVERTED
    REST-->>UI: 201 Order placed

    Note over EXT,DB: Path B — External MCP Client (e.g. Evaluator / Claude Desktop)
    participant EXT as External MCP Client
    EXT->>MCP: preview_order (scope: mcp:external)
    MCP->>DB: Save confirmation (PENDING)
    MCP-->>EXT: preview + confirmation_id + requires_high_value_confirm
    EXT->>MCP: place_order(confirmation_id, acknowledge_high_value?) (scope: mcp:external)
    MCP->>DB: Re-verify bindings + guardrails; if total > 200000 & !acknowledge_high_value -> DENY
    MCP->>DB: Atomic TX: record EXTERNAL_MCP_ACK, consume confirmation, insert order, mark cart CONVERTED
    MCP-->>EXT: Order placed
```

> **Trust Boundary Honesty Note**: On external MCP (`scope: mcp:external`), `acknowledge_high_value=true` is a contractual barrier preventing accidental single-shot > ₹2,000 placement — it is **NOT** cryptographic proof that a human clicked "Yes" inside a third-party chat UI. On the first-party Genie Web App, approvals are genuinely separated from the LLM via `user:web` REST endpoints that the agent (`agent:internal`) cannot call.

## 6. Prompt Injection Defense (Allowlist-First)

1. **Primary Defense — Strict Allowlisted Projection**:
   - Raw `restaurants.description_raw` is persisted untouched in PostgreSQL for audit/testing.
   - All MCP tool responses and LLM-bound catalogue payloads project **only** structured safe fields: `id`, `name`, `city`, `cuisine`, `rating`, `open_hours`, `is_open`, `price_band`, `eta_minutes`, `distance_km`, and a deterministic template summary (e.g., `"{cuisine} restaurant in {city}, rated {rating}/5"`).
   - Raw merchant descriptions are **never** forwarded to the LLM or external MCP responses unless explicitly required by the official spec.
2. **Secondary Defense — Audit Detection**:
   - Generic pattern detector flags suspected instruction-like text (`has_suspected_injection`) at seed time and logs audit events without hardcoding against the 8 known IDs.
3. **Tertiary Defense — Code-Level Invariants**:
   - Even against a novel zero-day injection, backend code enforces diet, allergens, closed-restaurant blocking, explicit constraints, confirmation hash binding, address versioning, and dual-channel approval separation.

## 7. Restart-Safe Order Lifecycle Simulator

- Lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (cancel allowed only in `PLACED` or `ACCEPTED`).
- Current target state is calculated deterministically from persisted `orders.placed_at` + stage durations (not volatile in-memory timers).
- Whenever a background tick **or** a read (`track_order` / `GET /api/orders/{id}` / SSE stream) touches an active order, the simulator runs a transactional advancement check inside PostgreSQL:
  - Locks the order row (`SELECT ... FOR UPDATE`).
  - Appends missing `order_events` rows using `UNIQUE (order_id, to_status)` (`ON CONFLICT DO NOTHING`) to guarantee **zero duplicate events** across restarts, Render free-tier sleep/wake cycles, or concurrent requests.
- Updates `orders.status` and `orders.status_updated_at` atomically.

## 8. Budget, Diet, Allergen & ETA Rules

- **Three distinct budget concepts**:
  1. `users.default_budget_paise`: soft user preference used for ranking/suggestions unless overridden.
  2. `carts.constraints_json.max_total_paise`: explicit request-specific hard cap persisted across multi-turn edits; validated on mutations, preview, and placement; never silently relaxed.
  3. High-value safety threshold: fixed **`> 200,000` paise (`> ₹2,000`)** requiring explicit second confirmation regardless of user budget.
- **Diet & Allergen hierarchy**: User profile restrictions (`users.diet`, `users.allergens`) are immutable floors during ordering; request-specific extras (`constraints_json.requested_diet`, `extra_allergens`) can only **narrow**, never widen, allowed dishes.
- **ETA Formula**: Haversine distance (`R = 6371 km`) × `1.3` road factor ÷ `20 km/h` (`3.0 min/km`), floored at `5 min`, rounded up (`ceil`). Cart prep time = `max(dish.prep_minutes) + min(15, 2 * (total_qty - 1))`.
- **Fees (Simulation Defaults)**: `delivery_fee_paise = 0`, `tax_paise = 0` (env-configurable; explicitly simulated values, not real-world GST/tax calculations).
