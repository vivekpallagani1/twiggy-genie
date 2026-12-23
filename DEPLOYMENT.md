# DEPLOYMENT.md — Public HTTPS Deployment Readiness (Render + Neon + Vercel)

> **Status**: Local `/mcp` and REST API verified; public deployment requires user-owned Render, Neon, Vercel, and public GitHub accounts (no accounts created or paid services activated automatically).

## 1. Verified Free-Tier & Compatibility Notes (Checked Dec 22, 2026)
- **PostgreSQL 16 (Neon)**: Free tier supports PostgreSQL 16 over SSL (`sslmode=require`), **1 GB** storage per project, **100 CU-hours/month** compute (autoscales up to 2 CU), and scales to zero after 5 minutes of inactivity. Use the direct (non-pooler) endpoint for `alembic upgrade head` and pooled/direct SSL connection for runtime.
- **Backend + `/mcp` (Render Web Service)**: Free tier supports custom `Dockerfile` / Python 3.12 with **750 free instance hours/month**; spins down after **15 minutes** of inactivity (~1-minute cold start) and has an ephemeral filesystem. Render **must** use the **repository root** as the Docker build context and `backend/Dockerfile` as the Dockerfile path (because `backend/Dockerfile` copies `backend/requirements.txt`, `data/`, `evals/`, and `backend/`). `backend/Dockerfile` binds to `--port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}`, and `Settings` auto-binds `agent_mcp_base_url` to `http://127.0.0.1:${PORT}` when `PORT` is set.
- **Frontend (Vercel Hobby)**: Supports Next.js 15 App Router with Fluid Compute (**300s** `maxDuration` on `/api/[...path]` proxy, **120s** gateway idle timeout). Leave `NEXT_PUBLIC_API_BASE_URL` unset in Vercel and set `BACKEND_INTERNAL_URL=https://<your-render-host>` so browser requests use the same-origin `/api/[...path]` proxy and `HttpOnly` `SameSite=Lax` refresh cookies work without cross-site cookie issues.

## 2. Production Startup & Reverse Proxy Command
```bash
uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}
```
> **Render Docker Context**: Set Docker Build Context to the **repository root** (`.`) and Dockerfile Path to `backend/Dockerfile`. Do **not** set `backend/` as the build context.
> **Proxy Trust**: Keep `FORWARDED_ALLOW_IPS=127.0.0.1` as the restrictive default. Do not use `*` in production; verify actual Render reverse-proxy source IPs/CIDRs during Phase 9C before widening `FORWARDED_ALLOW_IPS`.

## 3. Required Production Environment Variables
### Render (Backend)
- `ENVIRONMENT=production`
- `DATABASE_URL=postgresql+psycopg://<user>:<url-encoded-password>@<neon-host>/<db>?sslmode=require`
- `JWT_SECRET_KEY=<>=32-char random hex>` (startup fails if placeholder or `< 32` chars)
- `JWT_ISSUER=twiggy-genie`
- `JWT_AUDIENCE=twiggy-genie-api`
- `GEMINI_API_KEY=<rotated-gemini-api-key>`
- `GEMINI_MODEL=gemini-3.5-flash-lite`
- `CORS_ORIGINS=https://<your-vercel-domain>`
- `REFRESH_COOKIE_SECURE=true`
- `REFRESH_COOKIE_SAMESITE=lax`
- `MCP_ALLOWED_HOSTS=<your-render-hostname>,127.0.0.1:*,localhost:*`
- `FORWARDED_ALLOW_IPS=127.0.0.1` *(restrictive default; verify actual Render reverse-proxy source IPs during Phase 9C before widening—never use `*` in production)*
- `DATA_DIR=/app/data`
- `HIGH_VALUE_THRESHOLD_PAISE=200000` (cannot exceed `200000`)

### Vercel (Frontend — Root Directory: `frontend`)
- `BACKEND_INTERNAL_URL=https://<your-render-hostname>`
- Leave `NEXT_PUBLIC_API_BASE_URL` unset so browser calls route through the same-origin `/api/[...path]` proxy.

## 4. Production Database Strategy (Neon PostgreSQL 16 — Clean Slate)
- **Never** export or upload local users, password hashes, carts, orders, chat logs, or test data into production.
- Provision a fresh Neon PostgreSQL 16 database with `sslmode=require`.
- Use the **direct** (non-pooler) Neon connection string for `alembic upgrade head`, and either direct or pooled SSL connection for runtime (`pool_size=5`, `max_overflow=5`, `pool_recycle=300` configured in `backend/app/db/session.py`).
```bash
cd backend
alembic upgrade head
alembic current          # expect 0004_phase8_user_preferences (head)
alembic check
python -m app.scripts.validate_dataset
python -m app.scripts.seed
```
- Verify catalogue counts in production: `120` restaurants, `3,000` dishes, `6` cities, `0` orphaned dishes.

## 5. Health, Readiness & Live Verification
- Healthcheck path: `/health` (`200 OK`)
- Readiness path: `/ready` (`200 OK` when PostgreSQL `SELECT 1` succeeds; `503` otherwise)
- Post-deploy MCP smoke check:
  1. `POST https://<backend-domain>/api/eval/token` with `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`
  2. Connect MCP Inspector (`--transport http`) to `https://<backend-domain>/mcp` with `Authorization: Bearer <token>`.

## 6. Phased Deployment Sequence (GitHub → Neon → Render → Vercel)
*(Firebase Hosting, Firebase App Hosting, Firebase Auth, and Firestore are cancelled and unused.)*
- **Phase 9A**: Secret scan, credential rotation confirmation, local Git initialization/commit, and sanitized review ZIP (**completed**).
- **Phase 9B**: Public GitHub publication (`https://github.com/vivekpallagani1/twiggy-genie`, CI run `51128893852` green), Neon PostgreSQL 16 (`twiggy-genie-prod`, `aws-ap-southeast-1`, `production` branch, `twiggy_genie`), Alembic `0004_phase8_user_preferences`, dataset validation, and idempotent catalogue seeding (`120` restaurants, `3,000` dishes, `0` user rows) (**completed**).
- **Phase 9C**: Render Docker web service deployment (`twiggy-genie-backend-jtw8.onrender.com`, Singapore, Free, repo root context, `backend/Dockerfile`, deployed commit `1f32ba31f21ff5b8d7fd5b94dd00529d5eff0a2e`) — `/health` (`200`), `/ready` (`200`), auth/cookies, `/api/eval/token`, remote `/mcp` (`14` tools), live `gemini-3.5-flash-lite` SSE, order SSE, preferences, and CORS/MCP-host protection verified (**completed**).
- **Phase 9D**: Vercel Next.js deployment (`https://twiggy-genie-tau-sable.vercel.app`, Hobby, root directory `frontend/`, `BACKEND_INTERNAL_URL=https://twiggy-genie-backend-jtw8.onrender.com`, `NEXT_PUBLIC_API_BASE_URL` unset, Render `CORS_ORIGINS` updated to `https://twiggy-genie-tau-sable.vercel.app`) (**completed**).
- **Phase 9E**: Production E2E verification across Vercel + Render + Neon + Gemini (responsive browser flows, proxy/CORS/cookies, `14` remote `/mcp` tools, `PLACED → DELIVERED` live tracking, G2 personalization, 7-case bounded smoke eval, and `docs/screenshots/production/`) (**completed**).
- **Phase 10**: Final submission links, evaluation summary, and technical walkthrough prep (**next**).
