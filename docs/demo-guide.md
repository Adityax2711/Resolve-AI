# ResolveAI — Interactive Demo Guide (Offline Zero-Key Mode)

This walkthrough demonstrates ResolveAI's core safety architecture end-to-end using local seeded synthetic data (`LLM_PROVIDER=mock`, zero external API keys, 100% simulated refunds).

---

## 1. Prerequisites
1. PostgreSQL 16 (`pgvector`) and Redis 7 running locally.
2. Backend migrated and running (`http://127.0.0.1:8000`) with `SEED_ON_STARTUP=true`.
3. Frontend running (`http://127.0.0.1:3000`).

### Seeded Operator Credentials (Password: `ResolveAI-Dev-2026!`)
- **Admin**: `admin@resolveai.dev`
- **Senior Reviewer**: `senior@resolveai.dev`
- **Reviewer**: `reviewer@resolveai.dev`
- **Analyst**: `analyst@resolveai.dev`

---

## 2. Walkthrough Steps

### Step 1 — Sign In & Session Security
1. Open `http://localhost:3000/login`.
2. Sign in as `analyst@resolveai.dev`.
3. Open Browser DevTools -> Application -> `localStorage` & `sessionStorage`: both are empty because JWT access & refresh tokens live exclusively in `HttpOnly` BFF cookies.
4. Observe the **Operations Overview** (`/`): KPI cards, per-currency refund volume (USD separated cleanly from EUR), risk tier distribution, and system readiness badge.

### Step 2 — Autonomous Investigation & Deterministic Gate (Scenario 1)
1. Click **New Investigation** (`/investigations/new`).
2. Submit a low-risk claim within policy window and autonomous cap (\$150.00):
   - **Customer Email**: `alice.johnson@example.com`
   - **Order Reference**: `ORD-10001`
   - **Complaint**: `Ceramic mug arrived cracked inside shipping box.`
   - **Requested Amount**: `45.00` | **Currency**: `USD` | **Simulation Mode**: checked
3. Click **Run Investigation Workflow**.
4. On `/investigations/<case_id>`:
   - Compare **AI Advisory Recommendation** (`mock` classification/recommendation) side-by-side against **Deterministic Decision Gate** (autonomous Python rule checks).
   - Inspect the **9-node LangGraph execution trace** and live SSE status updates.
   - Verify the simulated `RefundTransaction` ledger record (zero real payment gateway calls).

### Step 3 — High-Risk Escalation & Human-in-the-Loop Approval
1. Submit a flagged/high-value investigation (e.g., Customer Email `diana.frost@example.com` or amount `250.00` USD) -> workflow interrupts cleanly at `queue_for_human` with status `PENDING_HUMAN`.
2. Sign out and sign in as `reviewer@resolveai.dev` (or `senior@resolveai.dev` for critical/high-tier escalations).
3. Open **Human Review Center** (`/reviews`), click the escalated case, inspect evidence/risk factors/policy excerpts, click **Assign to Me**, enter a rationale, and **Approve** (or **Reject** / **Request More Info**).
4. Note how deterministic rules still revalidate order balance, currency, and role caps before resuming LangGraph and recording the simulated transaction.

### Step 4 — Policy Search, Immutable Audit Trail & RBAC Admin
1. Open **Policy Library** (`/policies`) and search `"damaged"` to inspect PostgreSQL Full-Text Search passage highlights.
2. Sign in as `admin@resolveai.dev`:
   - Open **Audit Trail** (`/audit-logs`) to view SHA-256 hash-chained (`prev_hash` -> `entry_hash`) immutable records with PII/secret redaction.
   - Open **User Administration** (`/admin/users`) to view RBAC roles and toggle status/role (all changes append new audit records).
