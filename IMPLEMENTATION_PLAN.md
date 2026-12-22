# IMPLEMENTATION_PLAN.md — Deadline-Driven Development Roadmap

> **Official Competition Window**: December 21, 2026 (12:00 AM IST) → **December 27, 2026 (11:59 PM IST)**
> **Target Submission Readiness**: **December 27, 2026, 6:00 PM IST**
> **Critical Rule**: Mandatory requirements score points **only if working on the live deployment**. Evaluation is **50% project / 50% technical walkthrough**.

## Schedule Overview

| Date (IST) | Focus | Key Deliverables |
|------------|-------|------------------|
| **Dec 22** | Phase 1 (approved) & start Phase 2 | Foundation, `backend/` & `frontend/` structure, PostgreSQL 16 schema (15 tables), Alembic migration, dataset validator, idempotent seed script, basic tests; Auth + `/api/eval/token` if time permits |
| **Dec 23** | Phase 2 & Phase 3 | Complete Auth/Profiles/Addresses/`/api/eval/token`; catalogue search & Haversine ETA; cart with persistent constraints; deterministic guardrails; preview, dual-approval confirmation, atomic placement, cancellation, tracking, restart-safe lifecycle simulator |
| **Dec 24** | Phase 4 + **Initial Deploy** | Remote Streamable HTTP `/mcp` server with all 8 mandatory tools & dual-scope JWT enforcement; real MCP client verification; **deploy backend + `/mcp` + Neon PostgreSQL 16 early (Render + Neon)** |
| **Dec 25** | Phase 5 & Phase 7 | Genie AI agent (`google-genai` Flash, configurable model ID verified live, HTTP MCP client, multi-turn, clarifying Qs); functional Next.js frontend with trusted 1-step/2-step confirmation UI, SSE streaming, tool trace, and live cart (deploy frontend to Vercel) |
| **Dec 26** | Phase 6 + Phase 8 | Run official 40 intents (separate from adversarial suite); fix genuine failures; security audit; G2 preference memory & G3 live order tracking pushed into chat **only if M1–M6 are stable** |
| **Dec 27** | Phase 9 (Ready by 6 PM IST) | Final live deployment verification (incl. real MCP client against prod URL), README with honest measured eval numbers, demo walkthrough script, technical interview preparation |

---

## Phase 1 — Foundation, Database Schema & Seed Pipeline *(Current Phase — Approved)*

Scope strictly limited to:
1. Clean `backend/` and `frontend/` directory layout (no competing `apps/`).
2. Python 3.12-compatible FastAPI backend with pinned compatible dependencies.
3. PostgreSQL 16 configuration + Docker Compose (`postgres:16`, `backend`).
4. Environment validation (`Pydantic Settings`) + `.env.example` + secure `.gitignore` (no LLM key required in Phase 1).
5. `GET /health` and `GET /ready` (real DB connectivity check).
6. Corrected 15 SQLAlchemy 2 ORM models with all constraints, indexes, and foreign keys per `ARCHITECTURE.md`.
7. Alembic initial migration.
8. Dataset validation script (`backend/app/scripts/validate_dataset.py`).
9. Transactional, repeatable, idempotent seed script (`backend/app/scripts/seed.py`).
10. Basic automated test infrastructure (`pytest`) verifying config, health/readiness, schema constraints, active-cart uniqueness, and idempotent seeding.
11. Reproducible Windows + Docker setup instructions.

**Explicitly excluded from Phase 1**: Auth flows, business logic services, MCP tools, LLM integration, full frontend UI, bonus features.

---

## Phase 2 — Auth, Profiles, Addresses & `POST /api/eval/token`
- Argon2id password hashing, server-signed JWT access tokens with explicit scopes (`user:web`, `mcp:external`, `agent:internal`), rotating hashed `refresh_tokens`.
- Endpoints: register, login, refresh, logout, profile GET/PATCH (`profile_version` bump invalidates pending confirmations), addresses CRUD (in-place edit bumps `address.version` and invalidates pending confirmations).
- Mandatory `POST /api/eval/token` creating isolated user + city-centroid default address, returning `{"token": "..."}` with `mcp:external` scope.
- **Security invariants required for Phases 2–4**:
  - Every related `cart`, `address`, `confirmation`, and `order` record MUST belong to the authenticated user.
  - JWT scopes MUST be server-controlled.
  - External MCP credentials MUST NOT access trusted web approval endpoints.
  - Internal agent credentials MUST NOT autonomously place orders.
  - Evaluation tokens MUST be isolated from normal user account management.
  - Production/staging startup MUST reject insecure authentication and database configuration.

## Phase 3 — Deterministic Guardrails & Commerce REST API
- Pure guardrails: diet (`veg`/`jain`/`eggetarian`/`nonveg`), allergen hard block, closed restaurant (`is_open`), 3-tier budget separation, high-value (> ₹2,000), confirmation hash binding, allowlist catalogue projection + secondary injection audit detector.
- Shared domain services: catalogue SQL search + deterministic ranking, Haversine ETA, cart (persistent `constraints_json`, rejected mutations leave state unchanged), preview, trusted web approval endpoints (step 1 + step 2 for > ₹2,000), atomic placement (`FOR UPDATE` + `idempotency_keys` scoped by user+operation+key), cancellation, tracking, restart-safe lifecycle simulator (`UNIQUE (order_id, to_status)`).

## Phase 4 — Remote Authenticated MCP Server (`/mcp`) + Initial Live Deploy
- Official MCP Python SDK Streamable HTTP endpoint at `/mcp` with Bearer JWT auth.
- Exact 8 mandatory tools delegating solely to Phase 3 services.
- Server-enforced scope check: `agent:internal` cannot invoke external `place_order`.
- Allowlist response projection excluding raw `description_raw`.
- External MCP client verification + independent adversarial tests.
- Deploy backend + Neon PostgreSQL 16 (verify free tiers first).

## Phase 5 — Genie AI Agent & Multi-Turn Orchestration
- Verify live supported Gemini Flash model ID with `google-genai` SDK and free-tier quota before wiring.
- Real HTTP Streamable MCP client using `agent:internal` JWT.
- Bounded loop (`max_steps=8`, `max_tool_calls=12`, timeout), persistent `chat_sessions.context_json`, `chat_messages`.
- Ask-vs-act policy, multi-turn edits, preview-only boundary (never calls `place_order`).
- Defer Ollama until mandatory features pass.

## Phase 6 — Official Evaluation Suite & Independent Adversarial Suite
- `evals/run_eval.py` running all 40 preserved intents via `/api/eval/token` + `/mcp` + Genie agent.
- Report separately: original expected outcome, actual behavior, safety compliance, dataset limitations (Intent #5 & #6), and adversarial test results (real > ₹2,000, all 8 injected descriptions, novel payloads, explicit budget traps, cross-user, replay, concurrency).
- Analyze and fix at least one real failure; record honest measured numbers in `README.md`.

## Phase 7 — Next.js Frontend (Vercel) + G1 Streaming
- Strict TypeScript Next.js + Tailwind CSS + shadcn/ui + Lucide icons.
- Auth, Profile/Addresses, Catalogue Browse, Genie Chat Workspace (SSE streaming, collapsible tool trace, live cart sidebar), Order History/Tracker, Trusted 1-step/2-step Confirmation Cards.

## Phase 8 — G2 Preference Memory & G3 Live Order Tracking *(Conditional)*
- Only if M1–M6 pass on live deployment.
- G2: SQL-derived past-order preferences re-checked against current diet/allergens/`is_open`.
- G3: SSE push of `order_events` into chat.

## Phase 9 — Final Live Verification, Docs & Walkthrough Prep *(Ready 6 PM IST Dec 27)*
- Test deployed Vercel + Render + Neon stack end to end + real MCP client against live `/mcp`.
- Verify public GitHub repo (created after brief unlocks, no secrets).
- Prepare clear answers for the 50% technical walkthrough (why confirmation ID lives in code, ask vs. act, real eval failure & fix, dual-channel trust boundary, allowlist injection defense, restart-safe simulator).
