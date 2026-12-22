# Twiggy Genie Frontend

Next.js 15 App Router + TypeScript + Tailwind CSS frontend for Twiggy Genie.

## Features

- **Landing (`/`)**: Conversational ordering overview, safety guarantees, supported cities, and MCP compatibility summary.
- **Authentication (`/login`, `/register`)**: Cookie-backed `HttpOnly` refresh flow (`X-Refresh-Mode: cookie`) with in-memory access tokens (zero tokens in `localStorage`) and single-flight refresh rotation.
- **Profile & Addresses (`/profile`)**: All 4 diet modes (`veg`, `jain`, `eggetarian`, `nonveg`), all 7 canonical dataset allergens, default budget in INR, address CRUD with city-centroid fallback and optional browser geolocation, and **G2 Preference Memory** (favorite cuisines/dishes, typical spice/spending, personalization toggle, and reset with confirmation).
- **Restaurants & Menus (`/restaurants`, `/restaurants/[id]`)**: Filterable allowlisted catalogue (never renders `description_raw`), closed-restaurant locks, incompatible-dish indicators, and cart conflict handling.
- **Genie Workspace (`/genie`)**: 3-column desktop / drawer-based mobile chat UI with incremental `POST /api/genie/sessions/{id}/stream` SSE parsing, live MCP tool trace, authoritative `CartPanel`, `OrderConfirmationCard` (1-step `≤ ₹2,000` and separate 2-step `> ₹2,000` approval bound to `expected_confirmation_id`), and **G3 Live Order Tracking** pushed directly into chat.
- **Orders (`/orders`, `/orders/[id]`)**: Order history and live **G3 SSE** status timeline (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` + `CANCELLED`) via `GET /api/orders/{id}/events` with `Last-Event-ID` reconnect and polling fallback.

## Local Commands

```bash
cd frontend
npm install
npm run typecheck
npm run lint
npm test
npm run build
npm run test:e2e
```

## Docker

Run the full stack (PostgreSQL 16 + FastAPI + Next.js standalone on `http://127.0.0.1:3000`):

```bash
docker compose --profile web up -d --build --wait
```
