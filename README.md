# ResolveAI

**ResolveAI** is an autonomous customer refund resolution platform with deterministic Python authorization controls and human-in-the-loop (HITL) oversight.

> **Project Status**: **Phases 1–5 implemented and verified locally** (Foundation, LangGraph Engine, HITL/Observability API, Enterprise Frontend, Production Hardening, Automated E2E/Load Testing & CI/CD). Cloud deployment configurations are provided in `docker-compose.prod.yml` and `docs/deployment.md`.

---

## Core Safety & Architecture Principles

- **LLM Investigates; Deterministic Code Authorizes**: AI models classify requests and generate advisory recommendations, while deterministic Python risk scoring and authorization rules gate every refund.
- **Defense-in-Depth Refund Execution**: `create_refund` independently re-validates authorization references, remaining order balances (`BIGINT` minor units), and `idempotency_key` uniqueness inside PostgreSQL transactions.
- **Durable Execution & HITL Controls**: Designed around LangGraph `AsyncPostgresSaver` checkpoints, a PostgreSQL-backed `workflow_jobs` queue (`SELECT ... FOR UPDATE SKIP LOCKED`), and idempotent escalation/notification tools.
- **Honest Policy Retrieval**: Uses PostgreSQL Full-Text Search (`tsvector` + GIN index) in zero-key offline mode (`postgres_fts`), with `pgvector` ready for semantic hybrid retrieval when an embedding provider key is configured.
- **Append-Only Audit Trail**: `audit_logs` enforces immutability via a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`trg_audit_logs_append_only`) and a SHA-256 hash chain (`prev_hash` $\rightarrow$ `entry_hash`).
- **100% Synthetic Data**: Uses synthetic customers, orders, and ledger records with zero real payment gateway integration.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, `uv` |
| **Database & Cache** | PostgreSQL 16 + `pgvector`, Redis 7 (or Memurai on Windows) |
| **Security** | Argon2id password hashing, JWT Bearer auth, RBAC, Redis fail-closed rate limiting, security headers |
| **Agent Runtime** | LangGraph, `AsyncPostgresSaver`, provider adapter (`mock`, OpenAI, Anthropic, Gemini) |
| **Frontend** | Next.js 16 (`standalone` + `HttpOnly` BFF), React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, Lucide |
| **Monitoring, QA & CI/CD** | OpenTelemetry, Prometheus, Grafana, Langfuse, Vitest, Playwright, Locust, Bandit, `pip-audit`, GitHub Actions |

---

## Documentation Index

- **[Architecture, ER & LangGraph Diagrams](docs/architecture.md)** — System topology, LangGraph 9-node + HITL flow, database ER diagram, and security invariants.
- **[Cloud Deployment & Env Reference](docs/deployment.md)** — Free/low-cost cloud recommendations, full environment variable table, and `docker-compose.prod.yml` checklist.
- **[Performance Baseline & Query Audit](docs/performance.md)** — Local single-node Locust measurements (`510` reqs, `0.00%` error rate) and database index assessment.
- **[Operations & Incident Runbook](docs/runbook.md)** — Diagnostics for `/ready`, fail-closed `503` Redis alerts, `429` limits, audit-chain verification, and secret rotation.
- **[Interactive Demo Guide](docs/demo-guide.md)** — End-to-end operator walkthrough in offline zero-key mode.

---

## Repository Structure

```text
Resolve-AI/
├── .env.example
├── .github/workflows/ci.yml         # Backend, frontend, Playwright E2E, and Docker CI jobs
├── docker-compose.yml               # Full-stack local compose (+ observability profile)
├── docker-compose.prod.yml          # Hardened production compose (non-root, secrets required)
├── docs/                            # Architecture diagrams, deployment, performance, runbook, demo guide
├── monitoring/                      # Prometheus scrape config & provisioned Grafana dashboard
├── backend/
│   ├── Dockerfile                   # Multi-stage python:3.12-slim non-root image (UID 10001)
│   ├── pyproject.toml               # uv dependencies + bandit / pip-audit / locust / pytest
│   ├── alembic/                     # Migrations 0001–0004 (Postgres + pgvector + triggers)
│   ├── app/                         # FastAPI routes, middleware, LangGraph engine, services, tools
│   └── tests/                       # Unit, integration, concurrency, security, observability, Locust
└── frontend/
    ├── Dockerfile                   # Multi-stage node:22-alpine standalone non-root image (UID 10001)
    ├── src/                         # Next.js 16 App Router pages, BFF auth/SSE proxies, UI components
    ├── tests/                       # Vitest component/form/RBAC tests & Node unit tests
    └── e2e/                         # Playwright Chromium browser E2E suite
```

---

## Quick Start — Option A: Docker Compose (Recommended)

No paid API keys required (`LLM_PROVIDER=mock`, `RETRIEVAL_MODE=postgres_fts`).

1. **Create `.env` from the template**:
   ```bash
   cp .env.example .env
   ```

2. **Start PostgreSQL 16 (`pgvector`), Redis 7, and the FastAPI backend**:
   ```bash
   docker-compose up --build -d
   ```

3. **Verify health & readiness**:
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8000/ready
   ```
   Expected `/ready` response (`200 OK`):
   ```json
   {"status":"ready","checks":{"postgres":"ok","redis":"ok"}}
   ```

4. **Open Interactive API Docs**: `http://localhost:8000/docs`

---

## Quick Start — Option B: Local Backend Development (Docker or Native Windows DBs)

1. **Ensure PostgreSQL 16 (with `pgvector`) and Redis are running** on `localhost:5432` and `localhost:6379`:
   - **Docker**: `docker-compose up -d postgres redis`
   - **Native Windows (no WSL2/Docker)**: Install PostgreSQL 16 + `pgvector` (`vector.dll`) and Memurai Developer (`4.1.2`), then create the `resolveai` user and `resolveai` / `resolveai_test` databases:
     ```sql
     CREATE USER resolveai WITH PASSWORD 'resolveai_dev_password' CREATEDB SUPERUSER;
     CREATE DATABASE resolveai OWNER resolveai;
     CREATE DATABASE resolveai_test OWNER resolveai;
     ```

2. **Install dependencies and run migrations**:
   ```bash
   cp .env.example .env
   cd backend
   uv sync
   uv run alembic upgrade head
   ```

3. **Start the FastAPI server**:
   ```bash
   uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

---

## Running Checks & Tests

From `backend/`:

```bash
uv run ruff check .
uv run mypy app
uv run bandit -r app -ll
uv run pip-audit
uv run pytest -v
```

---

## Seeded Local Operator Accounts (Development Only)

Default password for all seeded local accounts: `ResolveAI-Dev-2026!`

| Email | Role |
|---|---|
| `admin@resolveai.dev` | `admin` |
| `senior@resolveai.dev` | `senior_reviewer` |
| `reviewer@resolveai.dev` | `reviewer` |
| `analyst@resolveai.dev` | `analyst` |

---

## Five-Phase Implementation Summary

- **Phase 1 — Foundation & Infrastructure**: FastAPI skeleton, SQLAlchemy 2 async models, `pgvector` + FTS setup, Alembic migrations, append-only hash-chained `audit_logs`, JWT/RBAC auth, health/readiness probes.
- **Phase 2 — Agent Engine & Guardrails**: Guarded investigation/refund tools, deterministic risk scoring & independent decision gate, `LLMProvider` adapter (`mock`, OpenAI, Anthropic, Gemini), 9-node LangGraph workflow with `AsyncPostgresSaver` HITL `interrupt`/`resume`, and investigation APIs.
- **Phase 3 — API Integration, HITL & Observability**: Short-lived JWT + rotating/revocable refresh tokens, permission-based RBAC, full `/api/v1/reviews` HITL lifecycle with concurrency protection & deterministic revalidation, SSE `/events` live stream, database-backed `/analytics` & redacted `/audit-logs`, Langfuse AI tracing, OpenTelemetry, Prometheus `/metrics`, and Grafana dashboards.
- **Phase 4 — Enterprise Operations Console (`frontend/`)**: Next.js 16 + Tailwind + TanStack Query UI with `HttpOnly` cookie BFF auth, Operations Dashboard, Case Directory (`GET /api/v1/refunds`), Live SSE Investigation Workspace, Human Review Center, Policy Library, Audit Trail, and User Administration.
- **Phase 5 — Production Readiness, Security, E2E, Load & CI/CD**: Production config guardrails, Redis fail-closed rate limiting with trusted-proxy anti-spoofing, HTTP security headers, sanitized 500 error responses with `X-Request-ID`, BFF refresh-race coalescing, concurrent DB idempotency/review tests, Vitest component tests, Playwright E2E suite, Locust load baseline, hardened non-root Dockerfiles, `docker-compose.prod.yml`, GitHub Actions CI, and operational docs.

---

## Phase 2: AI Agent & Refund Investigation Engine

### 9-Node LangGraph Workflow

1. `classify` — Classifies complaint category and extracts order/amount entities via `LLMProvider`.
2. `gather_evidence` — Calls `lookup_order` and `get_customer_history` with provenance tracking.
3. `check_policy` — Calls `search_refund_policy` (PostgreSQL FTS fallback or `pgvector` hybrid) and evaluates policy window.
4. `assess_risk` — Calls `run_fraud_check` for deterministic 0–100 risk scoring (no LLM-invented fraud).
5. `recommend` — Generates an advisory `RecommendationOutput` (never financial authorization).
6. `decision_gate` — Evaluates deterministic Python authorization rules (`integer` minor units + currency, configurable `AUTONOMOUS_REFUND_CAP_CENTS=15000`).
7. `execute_refund` — Calls `create_refund` (re-validates authorization, locks `orders` row, enforces `idempotency_key`, writes `audit_logs`).
8. `queue_for_human` — Calls `escalate_case` and pauses via LangGraph `interrupt()` at PostgreSQL checkpoint.
9. `notify_customer` — Calls `send_customer_message` with idempotency key and synthetic delivery.

### Phase 2 Environment Variables

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock`, `openai`, `anthropic`, or `gemini` |
| `LLM_MODEL` | `""` | Optional model override per provider |
| `LLM_TIMEOUT_SECONDS` | `30` | Provider HTTP timeout |
| `LLM_MAX_RETRIES` | `2` | Bounded retry count on transient failures |
| `RETRIEVAL_MODE` | `postgres_fts` | `postgres_fts` (keyword) or `hybrid_pgvector_fts` |
| `EMBEDDING_PROVIDER` | `none` | `none`, `openai`, or `gemini` |
| `EMBEDDING_DIMENSIONS` | `1536` | Configurable vector dimension |
| `AUTONOMOUS_REFUND_CAP_CENTS` | `15000` | Default auto-refund cap (USD 150.00) |
| `RISK_AUTO_APPROVE_MAX_SCORE` | `35` | Maximum risk score for autonomous approval |

### Example Investigation Request

```bash
# 1. Authenticate as analyst
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"analyst@resolveai.dev","password":"ResolveAI-Dev-2026!"}' | jq -r .access_token)

# 2. Start refund investigation
curl -X POST http://localhost:8000/api/v1/refunds/investigate \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_email": "alice.johnson@example.com",
    "order_ref": "ORD-10001",
    "reason_text": "My ceramic mug arrived cracked in the box.",
    "requested_amount_cents": 4500,
    "currency": "USD"
  }'
```

---

## Phase 3: Security, Human-in-the-Loop, SSE & Observability

### Authentication & RBAC Permission Matrix

- By default (`AUTH_REQUIRED=false`), the console opens directly with no login wall and uses the header **Operator Role Switcher** (`X-Operator-Role`, defaulting to `admin`). Set `AUTH_REQUIRED=true` in the backend environment to enforce mandatory Bearer JWT authentication.
- When JWT authentication is used, public registration (`POST /api/v1/auth/register`) creates an `analyst` account and rejects client-supplied roles; access tokens expire in `15` minutes (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15`) with rotating refresh tokens.

| Role | Permitted Capabilities |
|---|---|
| `analyst` | Read/investigate/retry permitted cases, subscribe to case SSE, read policies & non-workload analytics |
| `reviewer` | All `analyst` permissions + view review queue, assign/claim, request info, escalate, decide reviews up to `REVIEWER_REFUND_CAP_CENTS` |
| `senior_reviewer` | All `reviewer` permissions + decide escalated/critical-risk/high-value reviews + read redacted `/audit-logs` |
| `admin` | Full permissions including user/role management (`GET/PATCH /api/v1/admin/users`) |

### SSE Reconnect Behaviour (`/api/v1/refunds/{case_id}/events`)

- Redis Pub/Sub is a **transient live channel** and **does not support event replay**.
- On connect, the server immediately emits a PostgreSQL `snapshot` event followed by live workflow events and periodic `heartbeat` frames (`SSE_HEARTBEAT_SECONDS=15`).
- On disconnect/reconnect, clients **must** reconcile authoritative state via `GET /api/v1/refunds/{case_id}` or `GET /api/v1/refunds/{case_id}/status`.

### Observability & Monitoring Stack (Optional)

| Variable | Default | Description |
|---|---|---|
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Short-lived access token lifetime |
| `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token lifetime |
| `SSE_HEARTBEAT_SECONDS` | `15` | SSE keepalive heartbeat interval |
| `LANGFUSE_ENABLED` | `false` | Enable Langfuse tracing (safe no-op when `false`) |
| `LANGFUSE_PUBLIC_KEY` / `SECRET_KEY` | `""` | Langfuse project credentials |
| `OTEL_ENABLED` | `false` | Enable OpenTelemetry FastAPI/SQLAlchemy/HTTPX tracing |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `""` | Optional OTLP HTTP trace collector URL |
| `METRICS_ENABLED` | `true` | Expose Prometheus metrics at `GET /metrics` |
| `GRAFANA_ADMIN_USER` / `PASSWORD` | `admin` / `resolveai_grafana_dev` | Grafana login credentials |

Start core stack only:
```bash
docker-compose up --build -d
```

Start core stack + Prometheus (`:9090`) + Grafana (`:3001`):
```bash
docker-compose --profile observability up --build -d
```
Open Grafana at `http://localhost:3001` (sign in with `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD`) to view the provisioned **ResolveAI — Operational & AI Observability** dashboard.

---

## Phase 4: Enterprise Operations Console (`frontend/`)

- **Login-Free Console + Role Switcher BFF**: Opens `/` directly without login or sign-in prompts. All browser requests call Next.js Route Handlers (`/api/auth/me`, `/api/auth/role`, `/api/backend/[...path]`, `/api/sse/refunds/[caseId]`) forwarding the selected `resolveai_role` (`X-Operator-Role`) cleanly without storing secrets or tokens in `localStorage` or `sessionStorage`.
- **Pages**:
  - `/` (Operations Overview — live `/analytics/*` KPIs & per-currency totals; `/login` & `/register` redirect here)
  - `/cases` (Paginated Case Directory via `GET /api/v1/refunds`)
  - `/investigations/new` & `/investigations/[caseId]` (9-node LangGraph timeline, live SSE `/events`, AI advisory vs. Deterministic Decision Gate comparison)
  - `/reviews` & `/reviews/[reviewId]` (Human Review Center with assign, approve + deterministic revalidation, reject, request-information, escalate, and optimistic `version` checks)
  - `/policies` (Policy Library & retrieval mode search)
  - `/audit-logs` (`senior_reviewer` / `admin` read-only redacted SHA-256 hash-chain inspector)
  - `/admin/users` (`admin` role & status management)

### Running the Frontend Locally

1. Ensure PostgreSQL, Redis, and the FastAPI backend (`http://127.0.0.1:8000`) are running.
2. Start the Next.js console:
   ```bash
   cd frontend
   cp .env.example .env.local
   npm install
   npm run dev
   ```
3. Run frontend checks (`frontend/`):
   ```bash
   npx tsc --noEmit
   npm run lint
   npm test
   npm audit --omit=dev
   npm run build
   npx playwright test
   ```
4. Open `http://localhost:3000`.
