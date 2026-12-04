# ResolveAI — Cloud Deployment Recommendation & Production Guide

> **Deployment Status Clarification**: ResolveAI has **not** been deployed to a live cloud URL as part of Phase 5, and **zero paid cloud resources have been provisioned**. This document defines the recommended deployment topology, production configuration checklist, and Docker Compose production assets ([docker-compose.prod.yml](file:///c:/Users/Aditya%20Raj/OneDrive/Documents/Desktop/Resolve-AI/docker-compose.prod.yml)).

---

## 1. Cloud Deployment Recommendation

ResolveAI requires four runtime components:
1. **Frontend**: Next.js 16 standalone Node.js server (`frontend/Dockerfile`, port `3000`).
2. **Backend API**: FastAPI + Uvicorn Python 3.12 (`backend/Dockerfile`, port `8000`).
3. **Database**: PostgreSQL 16 with `pgvector` extension enabled (`vector`).
4. **Cache / PubSub / Rate Limits**: Redis 7+.

### Option A — Free / Low-Cost Managed PaaS Split (Recommended for Portfolio / Staging)
| Component | Recommended Provider | Notes & Constraints |
| --- | --- | --- |
| **PostgreSQL + `pgvector`** | **Neon** or **Supabase** (Free tier) | Supports `pgvector` natively; enable SSL (`sslmode=require` with `asyncpg` SSL query param or cert) and set `DB_POOL_SIZE=5` for serverless connection limits. |
| **Redis** | **Upstash Redis** (Free tier) | Supports `rediss://` TLS URLs; note SSE Pub/Sub consumes active connections, so keep concurrent SSE listeners bounded. |
| **Backend API (`:8000`)** | **Render Web Service** or **Google Cloud Run** | Deploy `backend/Dockerfile` (`USER 10001:10001`, `/health` probe). On Cloud Run/Render, keep min instances >= 1 if zero cold-start latency is needed for SSE. |
| **Frontend UI (`:3000`)** | **Cloud Run / Render / Vercel** | Deploy `frontend/Dockerfile` with `BACKEND_INTERNAL_URL` pointing to the backend's HTTPS origin and `COOKIE_SECURE=true`. |

### Option B — Single-VPS Docker Production Stack (Recommended for Cost-Predictable Production)
- **Host**: \$4–\$6/month Ubuntu VPS (e.g., Hetzner CX22 / DigitalOcean Droplet / AWS Lightsail) with Docker + Docker Compose v2 and a reverse proxy (Caddy or Nginx) terminating Let's Encrypt HTTPS in front of `127.0.0.1:3000` and `127.0.0.1:8000`.
- **Advantages**: Zero cross-region latency between Next.js BFF, FastAPI, PostgreSQL (`pgvector`), and Redis (`<1 ms`), full support for long-lived SSE streams, and optional Prometheus + Grafana observability on the same private Docker network.

---

## 2. Production Security & Environment Checklist

Before starting `docker-compose.prod.yml` or deploying to cloud:
1. Generate a high-entropy JWT secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Staging/production startup **rejects** the dev default secret.
2. Set `APP_ENV=production`, `DEBUG=false`, `SEED_ON_STARTUP=false`, `ALLOW_SELF_REGISTRATION=false`, and `RATE_LIMIT_FALLBACK_MODE=fail_closed` (enforced by `Settings.validate_production_guardrails`).
3. Set explicit `CORS_ORIGINS` (e.g., `["https://ops.yourdomain.com"]`); wildcard `"*"` is rejected in staging/production.
4. Set `COOKIE_SECURE=true` on the frontend and serve strictly over HTTPS.
5. Set `TRUSTED_PROXY_CIDRS` to your reverse proxy / load-balancer private subnet (e.g., `["172.16.0.0/12"]`) so `X-Forwarded-For` spoofing cannot bypass rate limits.
6. Set `METRICS_BEARER_TOKEN` if `/metrics` is reachable beyond a private VPC network.
7. Run migrations cleanly (`alembic upgrade head`) and bootstrap initial admin credentials securely via an operational script or temporary seed step rather than keeping `SEED_ON_STARTUP=true` permanently.
8. Keep all refund execution **100% simulated** (`RefundTransaction` ledger only; never connect real payment processor credentials).

---

## 3. Environment Variable Reference

| Variable | Default (Dev) | Production Requirement | Description |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | `production` | Activates production security guardrails and `Secure` backend cookies. |
| `DEBUG` | `false` | `false` (enforced) | Must remain `false` in staging/production. |
| `LOG_LEVEL` | `INFO` | `INFO` or `WARNING` | Structured JSON logging threshold. |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Required managed/local PG16+`pgvector` URL | Async SQLAlchemy + `asyncpg` connection URI. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `10` | Tune per DB connection limit | Async pool sizing. |
| `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE` | `30` / `1800` | `30` / `1800` | Pool wait timeout & stale connection recycle (seconds). |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Required Redis / `rediss://` URL | Rate-limiting state & SSE Pub/Sub broker. |
| `JWT_SECRET_KEY` | dev-only string | **Unique 32+ char secret** | Signs HS256/384/512 access JWTs. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | `15` | Short-lived access token lifetime. |
| `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | `7` | `7` | Refresh cookie/token family lifetime. |
| `ALLOW_SELF_REGISTRATION` | `true` | `false` recommended | Controls public `/api/v1/auth/register`. |
| `CORS_ORIGINS` | `["http://localhost:3000",...]` | Explicit HTTPS origin list | Wildcard `"*"` rejected in staging/prod. |
| `RATE_LIMIT_ENABLED` | `true` | `true` | Enables Redis rate-limiting middleware. |
| `RATE_LIMIT_FALLBACK_MODE` | `fail_closed` | `fail_closed` (enforced) | Returns `503` if Redis fails; `memory` forbidden in staging/prod. |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `20` | `10`–`20` | Per-IP auth endpoint rate limit. |
| `API_RATE_LIMIT_PER_MINUTE` | `120` | `120`–`300` | Per-user/IP API rate limit. |
| `TRUSTED_PROXY_CIDRS` | `[]` | Proxy CIDR list | Trusted proxy hops for `X-Forwarded-For` parsing. |
| `METRICS_BEARER_TOKEN` | `""` | Strong token if exposed | Optional bearer guard on `GET /metrics`. |
| `SEED_ON_STARTUP` | `true` | `false` | Disables automatic dev-password seeding on startup. |
| `LLM_PROVIDER` | `mock` | `mock` / `openai` / `anthropic` / `gemini` | Provider adapter for classification & advisory recommendation. |
| `RETRIEVAL_MODE` | `postgres_fts` | `postgres_fts` or `hybrid_pgvector_fts` | Policy search strategy. |
| `AUTONOMOUS_REFUND_CAP_CENTS` | `15000` | Explicit policy cap | Deterministic autonomous refund ceiling (`15000` = \$150.00 USD). |
| `REVIEWER_REFUND_CAP_CENTS` | `50000` | Explicit policy cap | Standard reviewer ceiling (`50000` = \$500.00 USD; higher requires `senior_reviewer` / `admin`). |
| `BACKEND_INTERNAL_URL` *(frontend)* | `http://127.0.0.1:8000` | Backend internal/HTTPS URL | Target URL used by Next.js BFF API & SSE proxies. |
| `COOKIE_SECURE` *(frontend)* | `false` | `true` | Forces `Secure` flag on BFF `HttpOnly` cookies. |

---

## 4. Running `docker-compose.prod.yml`

```bash
export POSTGRES_PASSWORD="<strong-db-password>"
export JWT_SECRET_KEY="<48-char-random-secret>"
export CORS_ORIGINS='["https://ops.yourdomain.com"]'
export COOKIE_SECURE=true

docker compose -f docker-compose.prod.yml up --build -d
docker compose -f docker-compose.prod.yml ps
```

Then place Caddy or Nginx on the host to terminate HTTPS on `:443` and proxy `/api/*` and UI traffic cleanly to `127.0.0.1:3000` (with `X-Forwarded-For` and `X-Forwarded-Proto` set).
