# AGENTS.md — Twiggy Genie Engineering Rules

> Permanent instructions for AI coding agents and human contributors working in this repository. Every new development phase MUST start by reading this file together with `ARCHITECTURE.md`, `REQUIREMENTS.md`, `IMPLEMENTATION_PLAN.md`, `PROGRESS.md`, and `DECISIONS.md`.

## 1. Source of Truth Hierarchy

1. `requirements/PROBLEM_STATEMENT.md` (official competition brief — highest priority).
2. `data/README.md` and the untouched files under `data/` (official dataset).
3. Supplementary official competition rules (recorded with source in `REQUIREMENTS.md`, e.g., "How Round 2 works" screenshot: Dec 21–27, 2026 IST; live deployment required; 50% project / 50% walkthrough).
4. `REQUIREMENTS.md` and `DECISIONS.md` (resolved conflicts, assumptions, contracts).
5. `ARCHITECTURE.md` and `IMPLEMENTATION_PLAN.md` (system design and roadmap).

If any prompt or instruction conflicts with `requirements/PROBLEM_STATEMENT.md`, **flag the conflict explicitly and prioritize the official requirement**.

## 2. Dataset Immutability Rules

- **NEVER** modify, overwrite, filter, or "fix" files in `data/` (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`).
- **Preserve all original IDs**: `R001`–`R120` for restaurants, `D0001`–`D3000` for dishes. Automated grading tests call tools with exact IDs (e.g., `get_menu("R001")`, `add_to_cart("D0001")`).
- **Reference dishes by `id`, never by name** — all 120 restaurants contain duplicate dish names with different prices, prep times, spice levels, or ratings.
- Preserve exact dataset quirks at ingestion:
  - `spice_level` ranges `0`–`5` (430 dishes have `0`), even though `data/README.md` says `1`–`5`.
  - `price_band` ranges `1`–`3` (0 restaurants have `4`), even though `data/README.md` says `1`–`4`.
  - All 8 prompt-injected `description` values remain in `restaurants.description_raw` untouched so security/injection defenses are tested realistically.
  - Original prices are stored as integers in rupees (`price_rupees`) alongside integer paise (`price_paise = price_rupees * 100`) for all monetary arithmetic.

## 3. Architecture & Repository Rules

- **Repository layout**: Use `backend/` and `frontend/` exclusively (never create competing `apps/backend` or `apps/web` trees).
- **Modular monolith** with clear layer separation:
  `Presentation (Next.js) → REST API / MCP Interface / Agent Orchestration → (Internal MCP Client over localhost HTTP) → Domain Services → Guardrails → Repositories → PostgreSQL 16`
- **Single source of truth for business logic**: Both FastAPI REST routes and MCP tools MUST delegate to shared domain services. Never duplicate pricing, filtering, ETA, diet, allergen, or confirmation logic.
- **No agent bypass**: The Genie web agent MUST use an MCP client over HTTP to discover and invoke the same `/mcp` tools exposed to external MCP clients (Claude Desktop, Cursor, MCP Inspector, official evaluator).
- **Database integrity**: Never silently substitute SQLite for PostgreSQL 16.
- **Avoid over-engineering**: No Redis, Kubernetes, microservices, vector databases, fine-tuning, paid maps APIs, or paid auth providers.
- **Monetary math**: Integer **paise** only inside domain/service/DB calculation paths (`1 INR = 100 paise`). Never use floating-point for totals, budgets, or confirmation hashes. Default simulated delivery fee = `0` paise and tax = `0` paise (configurable via env; explicitly simulation assumptions).
- **Distance & ETA**: Deterministic Haversine formula using restaurant `(lat, lng)` and user address `(lat, lng)` plus dish `prep_minutes`.

## 4. Non-Negotiable Security & Guardrail Rules

1. **Deterministic enforcement in backend code** — never rely solely on LLM system prompts.
2. **Never trust LLM-generated arguments** — validate every input with Pydantic v2 schemas and re-read authoritative DB records.
3. **Never accept `user_id`, `channel`, or approval flags from the LLM** as authority — identity and credential class derive strictly from the verified, server-signed JWT bearer token and its `scope` claim.
4. **Strict per-user isolation** — every cart, confirmation, order, chat session, audit query, and address query scopes by `authenticated_user.id`.
5. **Allergen & diet hard blocks** — `add_to_cart`, cart mutations, `preview_order`, and `place_order` MUST reject dishes violating the user's recorded `diet` (`veg`, `jain`, `eggetarian`, `nonveg`) or containing any recorded `allergen`. Ordinary chat requests must NEVER weaken profile restrictions. Rejected mutations leave existing cart state unchanged.
6. **Three distinct budget concepts**: Never conflate (a) `users.default_budget_paise` preference, (b) explicit request-specific limit persisted in `carts.constraints_json`, and (c) mandatory high-value confirmation threshold (`> 200,000` paise / `> ₹2,000`). Do not silently relax explicit constraints when no dish matches.
7. **Closed restaurant hard block** — reject orders when `restaurant.is_open == false` (do not block `is_open == true` restaurants based on wall-clock time; `open_hours` is advisory metadata).
8. **Indirect prompt injection defense (allowlist-first)**:
   - Treat ALL merchant-controlled text as untrusted.
   - Preserve `restaurants.description_raw` unchanged in PostgreSQL.
   - Use a **strict allowlisted response projection** for all MCP tool responses and LLM context — exclude raw `description` from agent-facing catalogue data unless explicitly required by the official spec.
   - Generate safe catalogue summaries solely from structured fields (`name`, `cuisine`, `city`, `rating`, `is_open`, `open_hours`, `price_band`).
   - Keep keyword/regex injection detection strictly as a **secondary audit mechanism** (never hardcode around the 8 known restaurant IDs).
9. **Never allow direct SQL execution by the LLM.**
10. **Binding, single-use confirmation flow**:
    - `place_order` MUST fail without a valid, unexpired, unconsumed, user-owned, securely random `confirmation_id` issued by `preview_order`.
    - Bind each confirmation to: `user_id`, `cart_id`, `cart_version`, `profile_version`, `address_id`, `address_version` (and address snapshot), `constraints_snapshot_json`, canonical items/quantities/unit-prices snapshot, and `total_paise` (plus SHA-256 payload digest).
    - Invalidate confirmations whenever cart items/quantities/constraints, profile diet/allergens, address contents (in-place edit bumps `address.version`), or restaurant open state changes.
    - Consume confirmations atomically inside a DB transaction (`SELECT ... FOR UPDATE` + conditional status check) to prevent replay and race conditions.
11. **Dual-channel authorization & high-value (`> ₹2,000` / `> 200,000` paise) confirmation**:
    - Distinguish **external MCP credentials** (`mcp:external`) from **internal Genie agent credentials** (`agent:internal`) via server-controlled JWT scopes.
    - Prevent the internal Genie MCP client from calling the external `place_order` placement path; Genie orders can ONLY be placed through trusted first-party user-interaction REST endpoints (NOT exposed as agent-callable tools).
    - Genie Web UI enforces explicit first approval POST and a separate second approval POST when `total_paise > 200000`.
    - External MCP `place_order` preserves the official 2-tool contract (`preview_order` → `place_order`) and requires optional `acknowledge_high_value=true` when `total_paise > 200000` (explicitly documented as a contractual check, NOT cryptographic proof of human consent).
12. **Idempotency**: Scope `idempotency_keys` to `(user_id, operation, key)` to prevent duplicate order placement under retries.
13. **Upcoming Auth & Authorization Invariants (Phases 2–4)**:
    - All related `cart`, `address`, `confirmation`, and `order` records referenced in any operation MUST belong to the authenticated user.
    - JWT scopes (`user:web`, `mcp:external`, `agent:internal`) MUST be strictly server-controlled (never derived from client/LLM input).
    - External MCP credentials (`mcp:external`) MUST NOT access trusted web approval endpoints.
    - Internal agent credentials (`agent:internal`) MUST NOT autonomously place orders.
    - Evaluation tokens (`POST /api/eval/token`) MUST be isolated from normal user account management (cannot manage/edit/delete regular users or access non-eval resources).
    - Production/staging startup MUST reject insecure authentication and database configuration (placeholder/short JWT secrets, default DB passwords, or weakened high-value threshold `> 200,000` paise).
14. **No secrets, no fake numbers, no system-wide changes without approval**: Never hardcode secrets, API keys, passwords, or evaluation metrics. Never weaken safety checks to pass tests.

## 5. Mandatory External Contract (Do Not Break)

- `POST /api/eval/token` accepts `{ "diet": "veg" | "jain" | "eggetarian" | "nonveg", "allergens": [...], "city": "...", "budget": 500 }` (`budget` optional), creates a fresh isolated user + default city address, and returns `{ "token": "..." }` usable as the MCP bearer token (`mcp:external` scope).
- Remote MCP endpoint at `/mcp` using the official MCP Python SDK with **Streamable HTTP** transport and Bearer JWT auth.
- Exact mandatory MCP tool names:
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `preview_order`
  - `place_order`
  - `track_order`
  - `cancel_order`

## 6. Incremental Engineering Workflow

For every phase:
1. Read `AGENTS.md`, `REQUIREMENTS.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`, `PROGRESS.md`, `DECISIONS.md`.
2. Inspect relevant existing files before changing anything.
3. State the mandatory requirement IDs targeted and a concise plan.
4. Implement **only** the requested phase — do not mix optional/bonus features before M1–M6 pass.
5. Write meaningful unit, integration, and security/guardrail tests.
6. Run tests and verify actual outputs. Never claim tests passed if not executed.
7. Update `PROGRESS.md` (and `DECISIONS.md` / `ARCHITECTURE.md` / `README.md` if affected) with real evidence.
8. Explain key technical decisions clearly for the technical walkthrough interview (50% of total score).

## 7. Safety & Git Hygiene

- Do not delete or rewrite working code unnecessarily.
- Do not use stubs/placeholders for mandatory requirements.
- Do not install system-wide software or run destructive DB/filesystem/Git/deployment commands without explicit user approval.
- Do not commit `.env`, secrets, tokens, or push to any remote repository without explicit user approval.
- Do not uninstall the user's existing Python 3.14 installation.
- Remember the competition rule: the GitHub repository must be public and created after the brief unlocks.
