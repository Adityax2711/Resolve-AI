# ResolveAI — System Architecture, Data Model & Agent Workflow

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    Browser["Operator Browser"]
    NextBFF["Next.js 16 BFF & UI\n(Direct Console + Role Switcher)"]
    FastAPI["FastAPI Backend API\n(RequestID + SecurityHeaders + RateLimit)"]
    LangGraph["LangGraph 9-Node Engine\n(AsyncPostgresSaver Checkpointer)"]
    LLM["LLM Provider Adapter\n(Mock / OpenAI / Anthropic / Gemini)"]
    Postgres["PostgreSQL 16 + pgvector\n(Domain Data + FTS + Audit Hash Chain)"]
    Redis["Redis 7\n(Rate Limits + SSE Pub/Sub)"]
    Obs["Observability Stack\n(Prometheus + Grafana + OTel + Langfuse)"]

    Browser -- "HTTPS / Operator Role Cookie" --> NextBFF
    NextBFF -- "X-Operator-Role + SSE Proxy" --> FastAPI
    FastAPI -- "SQLAlchemy Async + Row Locks" --> Postgres
    FastAPI -- "Fixed-Window Eval + Pub/Sub" --> Redis
    FastAPI -- "Start / Resume" --> LangGraph
    LangGraph -- "Advisory Only" --> LLM
    LangGraph -- "Checkpoints & Tools" --> Postgres
    FastAPI -- "Metrics / Traces (Redacted)" --> Obs
```

---

## 2. LangGraph 9-Node Investigation & HITL Workflow

```mermaid
flowchart TD
    Start(["START"]) --> Classify["1. classify\n(LLM intent & entity extraction)"]
    Classify -- "ok" --> Gather["2. gather_evidence\n(Customer, Order, Prior Cases)"]
    Classify -- "error" --> EndNode(["END / FAILED_ESCALATED"])

    Gather --> Policy["3. check_policy\n(PostgreSQL FTS / Hybrid Retrieval)"]
    Policy --> Risk["4. assess_risk\n(Deterministic Risk & Fraud Score)"]
    Risk --> Recommend["5. recommend\n(LLM Advisory Only)"]

    Recommend -- "ok" --> Gate["6. decision_gate\n(Deterministic Python Authorization Rules)"]
    Recommend -- "error" --> EndNode

    Gate -- "AUTO_APPROVE" --> Execute["7. execute_refund\n(Simulated Ledger + Idempotency Key)"]
    Gate -- "ESCALATE_HUMAN" --> Human["8. queue_for_human\n(LangGraph Interrupt + HumanReview)"]
    Gate -- "REJECT" --> Notify["9. notify_customer\n(Simulated Customer Message)"]

    Human -- "Human Approve + Revalidation" --> Execute
    Human -- "Human Reject" --> Notify
    Execute --> Notify
    Notify --> EndNode
```

### Mandatory Authorization Invariants
1. **No LLM Financial Authority**: `classify` and `recommend` produce advisory metadata only; `decision_gate` and `create_refund` enforce deterministic Python rules (`order_status`, remaining balance `BIGINT` minor units, explicit `currency`, policy window, risk tier, and `autonomous_refund_cap_cents`).
2. **Human Review Does Not Bypass Rules**: `approve_review` acquires row locks (`FOR UPDATE`) on `human_reviews`, `refund_cases`, and `orders`, validates optimistic `version`, re-runs deterministic `evaluate_human_review_authorization`, and issues a single-use `authorization_token` consumed atomically inside `create_refund`.

---

## 3. Core Database Entity-Relationship Model

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : owns
    USERS ||--o{ REFUND_CASES : assigned
    CUSTOMERS ||--o{ ORDERS : places
    CUSTOMERS ||--o{ REFUND_CASES : submits
    ORDERS ||--o{ REFUND_CASES : referenced_by
    REFUND_CASES ||--o{ AGENT_RUNS : executes
    REFUND_CASES ||--o{ RISK_ASSESSMENTS : scored_by
    REFUND_CASES ||--o{ HUMAN_REVIEWS : escalated_to
    HUMAN_REVIEWS ||--o{ REVIEW_EVENTS : logs
    REFUND_CASES ||--o{ REFUND_TRANSACTIONS : settles_sim
    REFUND_CASES ||--o{ CUSTOMER_MESSAGES : notifies
    REFUND_CASES ||--o{ AUDIT_LOGS : audited_in
    REFUND_CASES ||--o{ WORKFLOW_JOBS : queued_in
    POLICIES {
        uuid id PK
        string slug UK
        string category
        tsvector search_tsv
        vector embedding
    }
```

### Security & Integrity Controls
- **Monetary Precision**: Amounts use integer minor units (`BIGINT`) alongside explicit ISO `currency` codes; analytics aggregate strictly `GROUP BY currency`.
- **Append-Only Audit Chain**: `audit_logs` has PostgreSQL trigger `trg_audit_logs_append_only` rejecting `UPDATE` and `DELETE` statements and chains canonical SHA-256 hashes (`prev_hash` -> `entry_hash`).
- **Rate-Limit Fail-Closed**: `RateLimitMiddleware` buckets auth routes by trusted client IP (ignoring spoofed `X-Forwarded-For` unless peer matches `TRUSTED_PROXY_CIDRS`) and API routes by authenticated user `sub`; staging/production strictly forbid memory fallback and return `503` if Redis is unavailable.
