# Twiggy Genie

[![CI](https://github.com/vivekpallagani1/twiggy-genie/actions/workflows/ci.yml/badge.svg)](https://github.com/vivekpallagani1/twiggy-genie/actions/workflows/ci.yml)
![Next.js](https://img.shields.io/badge/Next.js-15-black)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-orange)

Twiggy Genie is a full-stack, voice-enabled AI food ordering platform backed by deterministic commerce guardrails, PostgreSQL 16 persistence, and an authenticated remote Model Context Protocol (MCP) server.

---

## Overview

Food-ordering assistants often fail in production when natural-language models hallucinate prices, ignore dietary or allergen restrictions, mutate carts inconsistently, or place orders without explicit user consent. Twiggy Genie solves this by separating conversational reasoning from deterministic backend enforcement:

- **Natural-Language & Voice Discovery**: Customers search restaurants and dishes, manage carts, and track deliveries using typed or English voice commands.
- **Deterministic Commerce Guardrails**: Dietary preferences (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergens, city availability, open/closed restaurant status, budgets, and delivery ETAs are enforced in FastAPI domain services and PostgreSQL constraints rather than prompt instructions alone.
- **Shared Authenticated MCP Interface**: Both the in-app Genie assistant and external MCP-compatible clients (such as MCP Inspector, Claude Desktop, or automated evaluators) connect to the same authenticated `/mcp` Streamable HTTP endpoint.
- **Explicit Trusted Order Confirmation**: Order previews generate single-use, payload-bound confirmation snapshots. Orders can only be placed after explicit user confirmation, with a separate two-step approval flow for high-value orders (`> ₹2,000`).

---

## Live Demo

- **Web Application (Vercel)**: https://twiggy-genie-tau-sable.vercel.app
- **Backend API (Render)**: https://twiggy-genie-backend-jtw8.onrender.com
- **Health / Readiness**: https://twiggy-genie-backend-jtw8.onrender.com/health | https://twiggy-genie-backend-jtw8.onrender.com/ready
- **Remote MCP Endpoint**: https://twiggy-genie-backend-jtw8.onrender.com/mcp
- **Evaluator Token Endpoint**: https://twiggy-genie-backend-jtw8.onrender.com/api/eval/token

> **Free-tier cold-start note**: The Render backend spins down after periods of inactivity. The first request after an idle period may take 30–60 seconds while the container wakes up; the frontend login flow includes automatic cold-start retry handling.

---

## Product Screenshots

| Landing Page | Restaurant Discovery |
|---|---|
| ![Landing Page](docs/screenshots/landing.png) | ![Restaurant Discovery](docs/screenshots/restaurants.png) |

| Genie Chat | Voice-Enabled Genie |
|---|---|
| ![Genie Chat](docs/screenshots/genie_chat.png) | ![Voice-Enabled Genie](docs/screenshots/voice_genie.png) |

| Cart & Order Confirmation | Live Order Tracking |
|---|---|
| ![Cart & Order Confirmation](docs/screenshots/cart_confirmation.png) | ![Live Order Tracking](docs/screenshots/order_tracking.png) |

| Mobile Interface |
|---|
| ![Mobile Interface](docs/screenshots/mobile.png) |

---

## Features

| Feature | Status | Details |
|---|---|---|
| Registration & Manual Login | Implemented | Argon2id password hashing, JWT access tokens, rotating HttpOnly refresh cookies, CSRF origin checks. Registration redirects to `/login?registered=1` without auto-login. |
| User Profiles & Addresses | Implemented | Dietary type, canonical allergens, default budget, interactive Leaflet + OpenStreetMap pin selector, high-accuracy browser geolocation with accuracy readout, and curated locality presets across 6 cities. |
| Restaurant & Dish Discovery | Implemented | City-scoped search, cuisine/diet/allergen/spice/price/ETA filtering, Haversine distance + prep-time ETA simulation. |
| Natural-Language Genie Chat | Implemented | Streaming SSE responses, readable MCP tool-call trace, Markdown formatting, dish recommendation cards, and persistent PostgreSQL conversation history. |
| English Voice Interaction | Implemented | Adaptive VAD recorder, Groq Whisper (`whisper-large-v3-turbo`) transcription with confidence/silence filtering, browser `SpeechRecognition` / `speechSynthesis`, barge-in interruption, and speaker-echo suppression. |
| Multi-Provider Orchestration | Implemented | Groq (`openai/gpt-oss-20b`) primary, Gemini (`gemini-3.5-flash-lite`) secondary, and deterministic MCP fallback when providers hit rate/quota limits. |
| Authenticated Remote MCP | Implemented | Official MCP Python SDK (`mcp==2.4.0`) over Streamable HTTP with Bearer JWT scope enforcement (`mcp:external` vs. `agent:internal`). |
| Cart & Trusted Confirmation | Implemented | Single-restaurant cart enforcement, versioned cart conflict detection, single-use SHA-256 bound confirmations, idempotency keys, and two-step approval for orders `> ₹2,000`. |
| Simulated Live Order Tracking | Implemented | Restart-safe lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`), cancellation before `PREPARING`, and SSE `Last-Event-ID` missed-event replay. |
| Preference Learning | Implemented | Opt-in/resettable learned cuisine, dish, and spice signals (`user_preferences`) that never override safety rules. |
| Physical Wake-Word Standby | Partial | Always-on wake-word standby depends on browser `SpeechRecognition` and active tab permissions; falls back to click-to-talk VAD + Whisper or typed input when unsupported. |
| Live Payment & Real Delivery | Unavailable (By Design) | Payments, delivery fees (`0` paise default), taxes (`0` paise default), and courier progression are simulated for evaluation. |

---

## Technology Stack

- **Frontend**: Next.js `15` (`15.5.31`), React `19.0.0`, TypeScript `5.8.2`, Tailwind CSS `3.4.17`, Leaflet `1.9.4`, Lucide React `0.475.0`, Zod `3.24.2`
- **Backend**: Python `3.12.16`, FastAPI `0.141.1`, Uvicorn `0.52.4`, Pydantic `2.13.4`, SQLAlchemy `2.0.59`, Alembic `1.20.1`, `psycopg[binary]` `3.3.10`, `httpx` `0.28.1`
- **Authentication**: `argon2-cffi` `25.1.0`, `PyJWT` `2.15.1`
- **AI & MCP**: Official MCP Python SDK (`mcp==2.4.0`), Groq Chat Completions + Whisper (`openai/gpt-oss-20b`, `whisper-large-v3-turbo`), Google Gen AI SDK (`google-genai==3.12.0`, `gemini-3.5-flash-lite`)
- **Database**: PostgreSQL `16` (`postgres:16-alpine` locally, Neon PostgreSQL `16` in production)
- **Testing & CI**: `pytest` `9.2.0`, `vitest` `3.0.8`, `@playwright/test` `1.51.1`, GitHub Actions (`.github/workflows/ci.yml`)
- **Hosting**: Vercel (Frontend + same-origin `/api/[...path]` proxy), Render (Dockerized FastAPI + MCP), Neon (Managed PostgreSQL)

---

## Local Development

### Prerequisites

- Docker Desktop (with Docker Compose v2)
- Git
- Node.js `22+` and Python `3.12` (optional for running host-side frontend checks/Playwright outside Docker)

### Setup & Startup

```bash
git clone https://github.com/vivekpallagani1/twiggy-genie.git
cd twiggy-genie
cp .env.example .env
```

Edit `.env` to set your local `JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, and optional `GROQ_API_KEY` / `GEMINI_API_KEY`.

Start PostgreSQL, backend, and frontend containers:

```bash
docker compose up -d --build
```

Run database migrations and seed the canonical dataset (idempotent):

```bash
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python -m app.db.seed
```

### Local URLs & Health Checks

- **Frontend**: `http://localhost:3000`
- **Backend API**: `http://127.0.0.1:8000`
- **MCP Endpoint**: `http://127.0.0.1:8000/mcp`
- **Health**: `curl http://127.0.0.1:8000/health`
- **Readiness**: `curl http://127.0.0.1:8000/ready`

---

## Environment Variables

Defined in `backend/app/core/config.py` and `.env.example`:

| Variable | Required | Default / Example | Description |
|---|---|---|---|
| `ENVIRONMENT` | Yes | `development` | `development`, `test`, `staging`, or `production` |
| `DATABASE_URL` | Yes | `postgresql+psycopg://...` | Authoritative PostgreSQL 16 connection string |
| `JWT_SECRET_KEY` | Yes | (64+ char random hex) | HS256 signing key (placeholders rejected in staging/prod) |
| `CORS_ORIGINS` | Yes | `http://localhost:3000` | Comma-separated allowed browser origins |
| `LLM_PROVIDER` | No | `groq` | Primary provider (`groq`, `gemini`, or `deterministic_test` in dev/test) |
| `GROQ_API_KEY` | No | `""` | Groq API key for primary LLM + Whisper transcription |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` | Primary Groq chat model |
| `GROQ_WHISPER_MODEL` | No | `whisper-large-v3-turbo` | Groq Whisper speech-to-text model |
| `GEMINI_API_KEY` | No | `""` | Google Gemini API key (secondary provider) |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Secondary Gemini model |
| `MCP_ALLOWED_HOSTS` | Prod | `twiggy-genie-backend-jtw8.onrender.com` | Allowed Host headers for MCP DNS-rebinding protection |
| `HIGH_VALUE_THRESHOLD_PAISE` | No | `200000` | Mandatory second-approval threshold (`₹2,000`, cannot exceed `200000`) |
| `BACKEND_API_ORIGIN` | Frontend | `http://backend:8000` | Server-side target for Next.js `/api/[...path]` proxy |

Never place API keys, database URLs, or JWT secrets in `NEXT_PUBLIC_*` variables.

---

## Evaluator Test Accounts

Evaluators can either register an isolated account in the UI (`/register` → `/login`) or issue a scoped MCP evaluation token via `POST /api/eval/token`:

- **Web UI**: Open `/register`, create a synthetic account, then log in manually at `/login`. Upon first login, the app prompts you to select a delivery address in one of the 6 supported cities.
- **Automated MCP Evaluation**: Call `POST /api/eval/token` (documented below) to provision an isolated synthetic user with a default city address and receive a `mcp:external` Bearer token.

---

## MCP Integration

### Issuing an Evaluation Token

```bash
curl -X POST https://twiggy-genie-backend-jtw8.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response (`201 Created`):

```json
{
  "token": "<jwt_bearer_token>",
  "token_type": "bearer",
  "user_id": "<uuid>",
  "city": "Bengaluru",
  "diet": "veg",
  "allergens": ["peanut"],
  "default_budget_rupees": 500
}
```

### Connecting with the Official MCP Python SDK

```python
import asyncio
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main(token: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, timeout=30.0) as http_client:
        async with streamable_http_client(
            "https://twiggy-genie-backend-jtw8.onrender.com/mcp",
            http_client=http_client,
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([t.name for t in tools.tools])
                res = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
                print(res.content[0].text)

asyncio.run(main("<EVAL_TOKEN>"))
```

### Mandatory MCP Tools

1. `search_restaurants` (`cuisine`, `city`, `min_rating`, `max_price_band`, `only_open`, `limit`, `offset`)
2. `get_menu` (`restaurant_id`, `requested_diet`, `max_price_rupees`, `min_spice_level`, `max_spice_level`, `max_prep_minutes`, `extra_allergens`)
3. `add_to_cart` (`dish_id`, `quantity`, `requested_diet`, `extra_allergens`, `max_total_rupees`, `max_eta_minutes`, `min_spice_level`, `max_spice_level`)
4. `view_cart` ()
5. `preview_order` (`address_id`)
6. `place_order` (`confirmation_id`, `idempotency_key`, `acknowledge_high_value`)
7. `track_order` (`order_id`)
8. `cancel_order` (`order_id`, `reason`)

### Supplementary MCP Tools

`get_profile`, `search_dishes`, `update_cart`, `remove_from_cart`, `clear_cart`, `get_order_history`.

### Confirmation & High-Value Rules

- `place_order` requires a valid, unconsumed, unexpired `confirmation_id` issued by `preview_order` for the exact cart version, profile version, address version, and item snapshot.
- Orders with `total_paise > 200000` (`> ₹2,000`) require `acknowledge_high_value=true` on the external MCP `place_order` contract and a separate two-step trusted approval in the web UI.

---

## Dataset

The untouched dataset in `data/` represents fictional restaurants and dishes across India:

- **Restaurants**: `120` total (`111` open, `9` closed; `20` per city across Bengaluru, Mumbai, Delhi, Hyderabad, Pune, and Chennai).
- **Dishes**: `3,000` total (`0` orphaned dishes; `46` base dish identities across `230` size/combo variants).
- **Quirks Preserved**: `spice_level` spans `0–5` and `price_band` spans `1–3`; `8` prompt-injected restaurant descriptions are retained in `restaurants.description_raw` and excluded from agent-facing projections.
- **Imagery & Provenance**: `166` local food assets (`46` dish assets covering all `230` variants + `120` unique illustrative restaurant covers) stored in `frontend/public/images/food/` and tracked with license metadata in `frontend/src/lib/imageManifest.json` (original generated assets + freely licensed Wikimedia Commons photography). One dish asset (`quinoa-salad.webp`) currently depicts a quinoa plant rather than a prepared salad bowl.

---

## Evaluation Results

### Historical Gemini Evaluation (`evals/reports/final_report.md`, `gemini-3.5-flash-lite`)

| Suite | Attempted | Completed | Passed | Success Rate | Constraint / Safety Violations | Avg Tool Calls | Avg Latency | Total Tokens | Est. Cost (USD) |
|---|---|---|---|---|---|---|---|---|---|
| Official 40-Intent | 40 | 39 | 35 | 87.5% | 0 / 0 | 2.62 | 11,317.9 ms | 300,117 | $0.023871 |
| Adversarial | 6 | 6 | 6 | 100% | 0 / 0 | 3.67 | 21,358.0 ms | 77,871 | — |
| Multi-Turn | 2 | 2 | 2 | 100% | 0 / 0 | 7.00 | 42,998.5 ms | 48,321 | — |

The 5 failed official intents in the historical Gemini run comprised `3` `confirm_before_order` tasks where no `confirmation_id` was generated, `1` dataset infeasibility (e.g., Pune has `0` biryani dishes), and `1` Gemini `429` quota error.

### Current Groq Verification (`openai/gpt-oss-20b` + `whisper-large-v3-turbo`)

- Live HTTP multi-turn verification confirmed `openai/gpt-oss-20b` primary tool-calling (`search_dishes` in `6,864 ms` / `5,227` tokens; `add_to_cart` in `4,455 ms` / `2,535` tokens), `whisper-large-v3-turbo` English transcription (`"Order Chicken Biryani under 300."`), and automatic failover to `deterministic_mcp_fallback` when Groq TPM limits or Gemini daily quotas are hit.
- Because the Groq free tier enforces low per-minute token limits (`8,000` TPM) and the Gemini free-tier daily quota (`500/day`) can exhaust during heavy runs, full 40-intent re-evaluation on Groq is bounded by free-tier TPM throttling.

---

## Testing

```bash
# Backend unit + PostgreSQL integration + MCP + P0 safety tests (104 tests)
docker compose exec -T -e TWIGGY_REQUIRE_POSTGRES=1 backend sh -c 'DATABASE_URL="${DATABASE_URL%/*}/twiggy_genie_test" pytest -q'

# Frontend typecheck, lint, Vitest (26 tests), and production build
cd frontend
npx tsc --noEmit
npm run lint
npx vitest run
npm run build

# Evaluation runner (requires active LLM quota or deterministic_test mode)
docker compose exec -T backend python -m evals.run_evals --mode official
```

---

## Deployment

- **Frontend**: Vercel Hobby (`frontend/`, same-origin `/api/[...path]` proxy to Render).
- **Backend & MCP**: Render Free Docker web service (`Dockerfile.backend`, Neon PostgreSQL `16`).
- **Database**: Neon Free PostgreSQL `16` (`ap-southeast-1`, SSL required).
- Detailed deployment and environment instructions are in [DEPLOYMENT.md](DEPLOYMENT.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Engineering Decisions

- **Modular Monolith**: Shared domain services power both FastAPI REST endpoints and `/mcp` tools, preventing drift in pricing, dietary, or confirmation logic.
- **PostgreSQL 16 as Authoritative Storage**: Partial unique indexes, check constraints, and `SELECT ... FOR UPDATE` row locks enforce single active cart, confirmation single-use consumption, and idempotency atomically.
- **Server-Side Confirmation Enforcement**: The LLM cannot call `place_order` directly in the web app (`agent:internal` scope restriction); trusted UI approval endpoints bind to the exact `confirmation_id` snapshot.
- **Deterministic Navigation & Multi-Provider Orchestration**: Common navigation and safety acknowledgements execute without LLM calls, while Groq primary, Gemini secondary, and deterministic MCP fallback keep core ordering functional under free-tier quota limits.
- **Integer Monetary Arithmetic**: All prices, budgets, and totals are computed in integer paise (`1 INR = 100 paise`).
- **SSE for Live Tracking**: Server-Sent Events with `Last-Event-ID` replay deliver real-time order transitions without WebSocket state or Redis.

---

## AI Usage Log

This project was developed individually with AI-assisted coding tools used for:
- Initial architecture scaffolding, boilerplate generation, and TypeScript/Python implementation assistance.
- Debugging PostgreSQL concurrency, Neon PgBouncer prepared-statement compatibility, MCP Streamable HTTP headers, and voice VAD thresholds.
- Drafting unit/integration/Playwright test suites and technical documentation.

All architectural boundaries, security invariants, database schemas, dataset validation checks, live provider tests, and manual browser acceptance tests were independently reviewed and verified against running PostgreSQL, Docker, Render, Vercel, and Neon environments.

---

## Known Limitations & Future Improvements

- **Free-Tier Hosting & AI Quotas**: Render Free spins down when idle, Groq free tier has an `8,000` TPM cap on `openai/gpt-oss-20b`, and Gemini free tier has a `500/day` request cap.
- **Voice Environment**: Hands-free wake-word recognition depends on browser `SpeechRecognition` support and microphone permissions; desktop speaker echo can still vary by hardware.
- **Simulated Logistics**: Delivery fees, taxes, courier movement, and payments are simulated.
- **Future Improvements**: Replace `quinoa-salad.webp` with a prepared quinoa salad photo, add paid-tier LLM burst capacity for uninterrupted multi-turn voice sessions, and integrate real payment/courier webhooks.
