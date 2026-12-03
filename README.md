# ResolveAI

**ResolveAI** is an autonomous customer refund resolution platform with deterministic Python authorization controls and human-in-the-loop (HITL) oversight.

> **Project Status**: **Phase 1 (Foundation & Infrastructure)** implemented. Phases 2–5 (LangGraph 9-node workflow, guarded tools, durable runner, Next.js 6-page console, and observability) are planned next.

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
- **Phase 2 — Agent Engine & Guardrails** *(Next)*: 7 guarded tools, deterministic risk scoring & independent decision gate, `LLMProviderAdapter`, and 9-node LangGraph workflow with `AsyncPostgresSaver` HITL `interrupt`/`resume`.
- **Phase 3 — Durable Workflow Runner & Core APIs**: PostgreSQL `workflow_jobs` worker, public refund submission, Case Inbox & SSE stream, Human Review Center API, live analytics, and Simulation Lab API.
- **Phase 4 — Enterprise SaaS Frontend**: Next.js + Tailwind + TanStack Query customer portal (`/submit`) and 6-page operator console.
- **Phase 5 — Observability, E2E & CI/CD**: OpenTelemetry, Prometheus, Grafana, optional Langfuse, Playwright E2E suite, and GitHub Actions.
