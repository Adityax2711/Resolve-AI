# ResolveAI

**ResolveAI** is an autonomous customer refund resolution platform with deterministic Python authorization controls and human-in-the-loop (HITL) oversight.

> **Project Status**: **Phase 1 (Foundation & Infrastructure)** and **Phase 2 (AI Agent & Refund Investigation Engine)** implemented. Phases 3–5 (durable `workflow_jobs` runner, Next.js 6-page console, and observability) are planned next.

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
| **Security** | Argon2id password hashing, JWT Bearer auth, RBAC (`analyst`, `reviewer`, `senior_reviewer`, `admin`) |
| **Agent Runtime *(Phase 2+)* ** | LangGraph, `AsyncPostgresSaver`, provider adapter (`mock`, OpenAI, Anthropic, Gemini) |
| **Frontend *(Phase 4)* ** | Next.js, React, TypeScript, Tailwind CSS, TanStack Query |
| **Monitoring & E2E *(Phase 5)* ** | OpenTelemetry, Prometheus, Grafana, Langfuse, Playwright, GitHub Actions |

---

## Repository Structure (Phase 1)

```text
Resolve-AI/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
└── backend/
    ├── Dockerfile
    ├── pyproject.toml
    ├── alembic.ini
    ├── alembic/
    │   ├── env.py
    │   └── versions/0001_initial_schema.py
    ├── app/
    │   ├── main.py                  # FastAPI entrypoint (/health, /ready, lifespan seeding)
    │   ├── core/                    # Config, async DB, Redis, Argon2/JWT security, exceptions
    │   ├── models/                  # 12 SQLAlchemy 2.0 ORM models
    │   ├── schemas/                 # Pydantic v2 request/response DTOs
    │   ├── services/                # Hash-chained audit log & PostgreSQL FTS policy search
    │   ├── seeds/seed_data.py       # Idempotent synthetic users, customers, orders & policies
    │   └── api/v1/                  # Auth (/auth/login, /auth/me) & policies (/policies)
    └── tests/
        ├── unit/                    # Config, security, audit hashing, ASGI health/auth unit tests
        └── integration/             # Live Postgres + pgvector + Redis migration & audit tests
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
uv run pytest tests/unit -v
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

## Five-Phase Implementation Roadmap

- **Phase 1 — Foundation & Infrastructure** *(Implemented)*: FastAPI skeleton, 12 Postgres models, `pgvector` + FTS setup, Alembic migrations, append-only hash-chained `audit_logs`, JWT/RBAC auth, health/readiness probes.
- **Phase 2 — Agent Engine & Guardrails** *(Implemented)*: 7 guarded tools, deterministic risk scoring & independent decision gate, `LLMProvider` adapter (`mock`, OpenAI, Anthropic, Gemini), 9-node LangGraph workflow with `AsyncPostgresSaver` HITL `interrupt`/`resume`, and investigation APIs.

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
- **Phase 3 — Durable Workflow Runner & Core APIs**: PostgreSQL `workflow_jobs` worker, public refund submission, Case Inbox & SSE stream, Human Review Center API, live analytics, and Simulation Lab API.
- **Phase 4 — Enterprise SaaS Frontend**: Next.js + Tailwind + TanStack Query customer portal (`/submit`) and 6-page operator console.
- **Phase 5 — Observability, E2E & CI/CD**: OpenTelemetry, Prometheus, Grafana, optional Langfuse, Playwright E2E suite, and GitHub Actions.
