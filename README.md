# ResolveAI

**ResolveAI** is an AI-powered customer refund investigation and approval platform. It automates refund checking while keeping strict safety rules and human reviewers in full control of financial decisions.

> **Live App:** [`https://resolve-ai-psi-ten.vercel.app`](https://resolve-ai-psi-ten.vercel.app)  
> **Safety Note:** All orders, customers, and refund transactions in this project are **100% synthetic (simulated)** for demonstration and testing — no real money or payment gateways are connected.

---

## What Does This Project Do?

Normally, handling customer refund requests takes manual work: reading the complaint, checking the order details, looking up company refund rules, checking for fraud risk, and deciding whether to approve, reject, or ask a senior team member.

**ResolveAI automates the investigation part and protects the money part:**

1. An operator launches an investigation from the **AI Investigation Launcher** on the Home Dashboard (`/`) or the **New Investigation** page (`/investigations/new`).
2. An AI workflow gathers evidence from the database, searches company refund policies, calculates a fraud/risk score, and writes an advisory recommendation.
3. **Deterministic Python safety rules** — *not* the AI — decide whether a refund is safe to auto-approve, must be rejected, or must be paused for a human reviewer.
4. If human review is needed, the workflow pauses safely in PostgreSQL, appears in the **Human Review Center**, and resumes once a reviewer approves or rejects it.
5. Every step is recorded in a tamper-evident **Audit Trail** and streamed live to the UI.

---

## Main Tasks & Features

- **Home Dashboard AI Investigation Launcher**: Immediately available on `/` with active `LLM` and `Retrieval` badges, editable claim fields, and **3 one-click AI demo scenarios** (`Auto-Approve ($45)`, `Human Review ($320)`, `Policy Reject ($75)`).
- **Login-Free Operations Console + Quick Role Switcher**: Opens directly on `/` without a login wall, with a header **Role** selector (`Admin`, `Senior Reviewer`, `Reviewer`, `Analyst`) to switch permissions immediately.
- **Automated 9-Step Refund Investigation**: Runs a stateful LangGraph workflow with PostgreSQL checkpoints so paused investigations can safely wait for human decisions.
- **Live Real-Time Updates (SSE)**: Streams workflow step progress directly to the investigation timeline using Server-Sent Events and Redis Pub/Sub.
- **Strict Deterministic Decision Gate**: Enforces exact integer math (`BIGINT` minor units + explicit ISO currency), delivery-window limits, fraud score thresholds, and an autonomous refund cap (`$150.00` by default) in plain Python code.
- **Human-in-the-Loop (HITL) Review Center**: Reviewers can claim cases, request more information, escalate to senior reviewers, reject claims, or approve refunds (with automatic rule re-validation and optimistic version locking).
- **Policy Library & Search**: Stores company refund policies in PostgreSQL and searches them with Full-Text Search (`postgres_fts`), with optional `pgvector` hybrid search when an embedding key is configured.
- **Tamper-Proof Audit Trail**: Every action writes to an append-only `audit_logs` table protected by a PostgreSQL trigger (`BEFORE UPDATE OR DELETE`) and a SHA-256 hash chain.
- **Zero-Key Offline / Free Mode**: Works completely offline or in free cloud tiers with `LLM_PROVIDER=mock` and `RETRIEVAL_MODE=postgres_fts`, or connects to Google Gemini, OpenAI, or Anthropic via environment variables.

---

## System Architecture

```text
+-------------------------------------------------------------------+
|                     User Browser (Web Console)                    |
+---------------------------------+---------------------------------+
                                  | HTTPS (Operator Role Cookie)
                                  v
+-------------------------------------------------------------------+
|               Frontend & BFF (Next.js 16 + React 19)              |
|  - Home AI Launcher, KPIs, Cases, Investigations, Reviews, Audit  |
|  - /api/auth/me, /api/auth/role, /api/backend/*, /api/sse/*       |
+---------------------------------+---------------------------------+
                                  | Private Service Binding (X-Operator-Role)
                                  v
+-------------------------------------------------------------------+
|               Backend API (Python 3.12 + FastAPI)                 |
|  - Security Headers, Request ID, Redis Fail-Closed Rate Limiting  |
|  - REST Endpoints (/api/v1/*), SSE Stream, /health, /ready        |
+----------------+---------------------------------+----------------+
                 |                                 |
                 v                                 v
+---------------------------------+   +-----------------------------+
|  LangGraph 9-Node Agent Engine  |   |   Redis 7 / Upstash Redis   |
|  - AsyncPostgresSaver Checkpts  |   |   - API Rate Limiting       |
|  - Mock / Gemini / OpenAI / Ant |   |   - Live SSE Pub/Sub Events |
+----------------+----------------+   +-----------------------------+
                 |
                 v
+-------------------------------------------------------------------+
|           PostgreSQL 16 + pgvector (Local or Neon Cloud)          |
|  - Customers, Orders, Refund Cases, Policy Docs (FTS / Vector)    |
|  - Human Reviews, Simulated Transactions, Hash-Chained Audit Logs |
+-------------------------------------------------------------------+
```

### How Frontend & Backend Connect

- **Browser -> Next.js BFF**: All UI requests stay on the same domain (`/api/backend/...`, `/api/sse/...`, `/api/auth/...`). No tokens or secrets are ever placed in `localStorage` or `sessionStorage`.
- **Next.js -> FastAPI**: On Vercel, `vercel.json` connects the Next.js frontend to the FastAPI backend through a private `BACKEND_INTERNAL_URL` service binding and top-level rewrites (`/api/v1/*`, `/health`, `/ready`, `/docs`).
- **Role Enforcement**: By default (`AUTH_REQUIRED=false`), the frontend sends the selected `X-Operator-Role` header to FastAPI, which loads the corresponding seeded operator from PostgreSQL and enforces RBAC rules. Setting `AUTH_REQUIRED=true` re-enables strict Bearer JWT login on protected API endpoints.

---

## Tools & Technologies Used

| Area | Tools & Libraries |
|---|---|
| **Frontend** | Next.js 16 (`standalone`), React 19, TypeScript 5, Tailwind CSS 4, TanStack Query 5, Recharts, Lucide Icons |
| **Backend** | Python 3.11 / 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async + `asyncpg`), Alembic, HTTPX, `uv` |
| **AI & Workflow** | LangGraph (`AsyncPostgresSaver`), LangChain Core, provider adapters (`mock`, Gemini, OpenAI, Anthropic) |
| **Database & Cache** | PostgreSQL 16 + `pgvector` (Neon Postgres on Vercel), Redis 7 / Memurai (Upstash Redis on Vercel) |
| **Security** | Argon2id (`argon2-cffi`), PyJWT, Role-Based Access Control (RBAC), Redis fixed-window rate limiter, security headers |
| **Monitoring & Logs** | Prometheus (`/metrics`), Grafana dashboard, OpenTelemetry, Langfuse (optional), SHA-256 append-only audit logs |
| **Testing & Quality** | `pytest`, `ruff`, `mypy`, `bandit`, `pip-audit`, Vitest, Node test runner, Playwright (Chromium E2E), Locust |
| **Deployment & CI/CD** | Vercel Services (Beta) via `vercel.json`, Docker & `docker-compose` / `docker-compose.prod.yml`, GitHub Actions |

---

## How the Project Works — Complete Step-by-Step

### Part 1: Opening the Console

1. Open the app (`https://resolve-ai-psi-ten.vercel.app` or `http://localhost:3000`).
2. The UI calls `/api/auth/me`, which asks FastAPI for the active operator (default: **Admin** — `admin@resolveai.dev`).
3. You immediately see the **AI Investigation Launcher**, live KPI cards, charts, and backend readiness (`postgres: ok`, `redis: ok`).
4. You can switch roles anytime from the top **Role** dropdown (`Admin`, `Senior Reviewer`, `Reviewer`, `Analyst`), which updates visible pages and backend permissions immediately.

### Part 2: Running a Refund Investigation (9 LangGraph Steps)

When you click a demo preset or submit a claim from the **AI Investigation Launcher** (or `/investigations/new`), FastAPI saves a `RefundCase` in PostgreSQL and runs this 9-node LangGraph pipeline:

1. **`classify`**: Reads the customer complaint and identifies the refund category (for example: `damaged`, `late_delivery`, `missing_item`, `wrong_item`, `duplicate_charge`, `changed_mind`).
2. **`gather_evidence`**: Fetches customer history, order amount, order status, delivery date, and any previous refunds from PostgreSQL.
3. **`check_policy`**: Searches the `policy_documents` table to find the matching company policy and checks whether the claim falls inside the allowed return window.
4. **`assess_risk`**: Computes a deterministic `0–100` risk score in Python based on account age, customer tier (`standard`, `vip`, `flagged`), claim amount, and prior refunds.
5. **`recommend`**: Generates a plain-English advisory suggestion (`RecommendationOutput`). **This step cannot authorize money.**
6. **`decision_gate`**: Runs strict deterministic Python rules:
   - Rejects if the order is already refunded or outside the policy window -> jumps to **Step 9**.
   - Escalates to human review if the order is missing, the customer is flagged, risk score exceeds `35`, currency mismatches, or the amount exceeds `$150.00` (`15000` cents) -> jumps to **Step 8**.
   - Otherwise authorizes an automatic simulated refund -> jumps to **Step 7**.
7. **`execute_refund`**: Locks the `orders` row (`FOR UPDATE`), re-checks the authorization decision and remaining balance, creates one idempotent simulated `RefundTransaction`, and logs to `audit_logs`.
8. **`queue_for_human`**: Creates a `HumanReview` ticket (`PENDING_HUMAN`) and pauses execution using LangGraph `interrupt()`.
9. **`notify_customer`**: Records an idempotent simulated customer notification (`CustomerMessage`) and marks the case finished.

### Part 3: Human Review Decision (When Paused at Step 8)

1. A **Reviewer**, **Senior Reviewer**, or **Admin** opens **Human Review Center** (`/reviews`).
2. They inspect the customer evidence, AI advisory summary, risk score, and rule check breakdown.
3. They can **Claim**, **Request Info**, **Escalate**, **Reject**, or **Approve**:
   - Choosing **Approve** acquires database row locks, checks the optimistic `version` number (preventing double-approvals), re-runs the deterministic rules, resumes the paused LangGraph thread at `execute_refund`, and sends the simulated customer notification.

---

## Sample Seeded Data (Ready to Test)

When the backend starts (`SEED_ON_STARTUP=true`), it automatically inserts sample policies, operators, customers, and orders:

| Customer Email | Order Ref | Scenario / What Happens |
|---|---|---|
| `alice.johnson@example.com` | `ORD-10001` | Standard customer, eligible damaged-item claim (`$45.00`) within 30d -> **Auto-Approved** |
| `marcus.chen@example.com` | `ORD-10002` | VIP customer, `$320.00` claim exceeds `$150` cap -> **Paused for Human Review (`PENDING_HUMAN`)** |
| `diana.frost@example.com` | `ORD-10003` | Flagged / new account (`$120.00`) -> **Paused for Human Review (`PENDING_HUMAN`)** |
| `carlos.vega@example.com` | `ORD-10004` | Delivered 50 days ago (`$75.00`, outside 30d rule) -> **Rejected by Deterministic Gate** |

---

## Project Folder Structure

```text
Resolve-AI/
├── vercel.json                      # Vercel Services config (Next.js + FastAPI + rewrites)
├── .vercelignore                    # Excludes virtualenvs, tests, and build artifacts
├── docker-compose.yml               # Local stack (Postgres, Redis, Backend + optional monitoring)
├── docker-compose.prod.yml          # Hardened production Docker setup
├── .github/workflows/ci.yml         # Automated CI (Backend, Frontend, Playwright E2E, Docker)
├── docs/                            # Architecture diagrams, deployment guide, runbook, benchmarks
├── monitoring/                      # Prometheus scrape config & Grafana dashboard
├── backend/
│   ├── alembic/                     # Database migrations (tables, pgvector, FTS, audit trigger)
│   ├── app/
│   │   ├── agent/                   # 9-node LangGraph workflow, tools, risk & gate rules
│   │   ├── api/v1/                  # FastAPI route handlers (refunds, reviews, policies, audit, admin)
│   │   ├── core/                    # Config, DB engine, migrations, Redis, security helpers
│   │   ├── llm/                     # LLM provider adapters (mock, gemini, openai, anthropic)
│   │   ├── middleware/              # Security headers, request ID, fail-closed rate limiter
│   │   ├── models/ & schemas/       # SQLAlchemy ORM models & Pydantic schemas
│   │   ├── seeds/                   # Idempotent sample users, customers, orders, policies
│   │   └── services/                # Business logic, audit hash chain, SSE, analytics
│   └── tests/                       # Unit, integration, concurrency, security & Locust load tests
└── frontend/
    ├── src/app/                     # Pages (/, /cases, /investigations, /reviews, /policies, /audit-logs, /admin/users)
    ├── src/app/api/                 # Next.js BFF proxies (/api/auth/me, /api/auth/role, /api/backend/*, /api/sse/*)
    ├── src/components/              # Dashboard Quick AI Launcher, charts, UI cards, role switcher, navigation shell
    ├── tests/                       # Vitest component tests & Node unit tests
    └── e2e/                         # Playwright Chromium end-to-end browser tests
```

---

## Running Locally

### Option 1: Docker Compose (Fastest Backend + DBs)

1. Copy the sample environment file:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL (`pgvector`), Redis, and FastAPI:
   ```bash
   docker-compose up --build -d
   ```
   *(Optional monitoring with Prometheus + Grafana on port `3001`: `docker-compose --profile observability up --build -d`)*
3. Verify the backend is ready:
   ```bash
   curl http://localhost:8000/ready
   ```
   Expected output: `{"status":"ready","checks":{"postgres":"ok","redis":"ok"}}`
4. Start the Next.js frontend in a second terminal:
   ```bash
   cd frontend
   cp .env.example .env.local
   npm install
   npm run dev
   ```
5. Open **`http://localhost:3000`** (Frontend Console) or **`http://localhost:8000/docs`** (FastAPI Swagger Docs).

### Option 2: Local Backend with `uv`

```bash
docker-compose up -d postgres redis
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

---

## Key Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | Local Postgres | Async PostgreSQL connection (`postgresql+asyncpg://...`, auto-normalized from Neon `POSTGRES_URL` on Vercel) |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Redis connection (auto-uses `KV_URL` on Vercel) |
| `AUTH_REQUIRED` | `false` | Keep `false` for login-free console + role switcher; set `true` to enforce Bearer JWT login |
| `JWT_SECRET_KEY` | Dev placeholder | Must be a strong 32+ character secret in staging/production |
| `LLM_PROVIDER` | `mock` | `mock` (offline/free), `gemini`, `openai`, or `anthropic` |
| `GEMINI_API_KEY` | `""` | Optional Google AI Studio key when `LLM_PROVIDER=gemini` |
| `RETRIEVAL_MODE` | `postgres_fts` | `postgres_fts` (keyword search) or `hybrid_pgvector_fts` |
| `AUTONOMOUS_REFUND_CAP_CENTS` | `15000` | Maximum automatic refund (`$150.00`) before requiring human review |
| `AUTO_RUN_MIGRATIONS` | `false` | Set `true` in serverless/cloud deployments to auto-apply Alembic migrations on startup |
| `SEED_ON_STARTUP` | `true` | Seeds sample policies, operators, customers, and orders |

---

## Running Tests & Quality Checks

**Backend (`backend/`):**
```bash
uv run ruff check .
uv run mypy app
uv run bandit -r app -ll
uv run pip-audit
uv run pytest -v
```

**Frontend (`frontend/`):**
```bash
npm run lint
npx tsc --noEmit
npm test
npm run build
npx playwright test
```

---

## More Documentation

- **[System Architecture & Diagrams](docs/architecture.md)** — Mermaid architecture flow, 9-node LangGraph flow, and database ER diagram
- **[Cloud Deployment Guide](docs/deployment.md)** — Production settings and checklist
- **[Performance Baseline](docs/performance.md)** — Locust load-test baseline & database index notes
- **[Operations & Incident Runbook](docs/runbook.md)** — Troubleshooting `/ready`, Redis `503` alerts, and audit-chain checks
- **[Interactive Demo Guide](docs/demo-guide.md)** — Walkthrough of investigation and review scenarios
