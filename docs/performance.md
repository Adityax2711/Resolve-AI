# ResolveAI — Performance Baseline & Query Assessment

> **Scope Disclaimer**: This document records a **measured local single-node baseline**, **not** proof of production scalability. Production capacity depends on multi-worker/multi-replica deployment, managed PostgreSQL IOPS/connection pooling, real LLM API latency (when using external providers instead of `mock`), and network topology.

---

## 1. Test Environment & Configuration

| Parameter | Measured Value |
| --- | --- |
| **Host OS** | `Windows-11-10.0.26300-SP0` |
| **CPU** | 4 physical cores / 8 logical processors |
| **System RAM** | 15.33 GB |
| **Python Runtime** | Python `3.13.2` (`uv` virtual environment) |
| **Application Server** | Single Uvicorn worker (`uvicorn app.main:app --host 127.0.0.1 --port 8010 --log-level warning`) |
| **PostgreSQL** | PostgreSQL `16.16` (64-bit, `resolveai_test` isolated database) |
| **SQLAlchemy Pool** | `pool_size=10`, `max_overflow=10`, `pool_timeout=30`, `pool_recycle=1800`, `pool_pre_ping=True` |
| **Redis** | Redis `7.2.5` (`redis://127.0.0.1:6379/0`) |
| **LLM / Retrieval Mode** | `llm_provider=mock`, `retrieval_mode=postgres_fts` |
| **Rate Limiting** | Active (`rate_limit_enabled=True`, `rate_limit_fallback_mode=fail_closed`), thresholds raised for baseline capture (`AUTH_RATE_LIMIT_PER_MINUTE=1000`, `API_RATE_LIMIT_PER_MINUTE=10000`) |

---

## 2. Locust Load Test Parameters

- **Script**: [locustfile.py](file:///c:/Users/Aditya%20Raj/OneDrive/Documents/Desktop/Resolve-AI/backend/tests/load/locustfile.py)
- **Tool**: Locust `2.48.0` (headless mode)
- **Command**: `uv run locust -f tests/load/locustfile.py --headless -u 15 -r 5 -t 20s --host http://127.0.0.1:8010 --only-summary`
- **Virtual Users (`-u`)**: `15` concurrent simulated operators (`admin@resolveai.dev`, `senior@resolveai.dev`, `reviewer@resolveai.dev`), each authenticating once in `on_start()`
- **Spawn Rate (`-r`)**: `5` users/second
- **Duration (`-t`)**: `20` seconds (wait time `0.2–0.8s` between tasks)

---

## 3. Measured Baseline Results (Verbatim Output)

| Method & Endpoint | Requests | Failures | Avg (ms) | Med / p50 (ms) | p95 (ms) | Max (ms) | Req/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /health` | 81 | 0 (0.00%) | 10 | 5 | 35 | 76 | 4.40 |
| `GET /ready` | 56 | 0 (0.00%) | 24 | 10 | 73 | 383 | 3.04 |
| `POST /api/v1/auth/login` | 15 | 0 (0.00%) | 658 | 660 | 756 | 756 | 0.82 |
| `GET /api/v1/refunds` | 80 | 0 (0.00%) | 32 | 18 | 66 | 388 | 4.35 |
| `GET /api/v1/analytics/overview` | 64 | 0 (0.00%) | 63 | 27 | 290 | 704 | 3.48 |
| `GET /api/v1/analytics/refunds` | 64 | 0 (0.00%) | 27 | 16 | 82 | 214 | 3.48 |
| `GET /api/v1/reviews` | 62 | 0 (0.00%) | 51 | 23 | 220 | 415 | 3.37 |
| `GET /api/v1/policies/search` | 48 | 0 (0.00%) | 38 | 17 | 140 | 198 | 2.61 |
| `GET /api/v1/audit-logs` | 17 | 0 (0.00%) | 37 | 22 | 198 | 198 | 0.92 |
| `POST /api/v1/refunds/investigate` | 23 | 0 (0.00%) | 521 | 410 | 1100 | 1665 | 1.25 |
| **Aggregated** | **510** | **0 (0.00%)** | **74** | **19** | **450** | **1665** | **27.72** |

### Key Observations from the Baseline
1. **Error Rate**: `0.00%` (0 failures across 510 requests, including 23 end-to-end 9-node LangGraph investigations with PostgreSQL checkpoint persistence).
2. **Read Throughput & Latency**: Paginated operational reads (`GET /api/v1/refunds`, `/analytics/refunds`, `/policies/search`, `/audit-logs`) stayed at **16–22 ms median** and **66–198 ms p95** on a single Uvicorn process.
3. **Auth CPU Bound (`POST /api/v1/auth/login`)**: Intentional Argon2id password hashing accounted for ~660 ms median login time (`0.82 req/s` during burst ramp-up).
4. **Synchronous Workflow Execution (`POST /api/v1/refunds/investigate`)**: Inline execution of the 9-node LangGraph graph + Postgres checkpointer took **410 ms median / 1100 ms p95** in `mock` LLM mode. Under external LLM APIs (10–30 s), offloading `start_investigation` onto the existing `workflow_jobs` table with dedicated background workers is recommended before scaling write concurrency.

---

## 4. Database Index & Query Plan Audit

Verified active indexes in PostgreSQL (`pg_indexes` on `public` schema):
- `audit_logs`: `audit_logs_pkey`, `ix_audit_logs_action`, `ix_audit_logs_case_id`, `ix_audit_logs_created_at`, `uq_audit_logs_event_id`.
- `human_reviews`: `human_reviews_pkey`, `ix_human_reviews_assigned_to`, `ix_human_reviews_case_id`, `ix_human_reviews_status`, `uq_human_reviews_auth_token`, `uq_human_reviews_pending_case`.
- `refund_cases`: `refund_cases_pkey`, `ix_refund_cases_assigned_to`, `ix_refund_cases_case_number`, `ix_refund_cases_customer_email`, `ix_refund_cases_customer_id`, `ix_refund_cases_is_simulation`, `ix_refund_cases_order_id`, `ix_refund_cases_status`, `uq_refund_cases_case_number`, `uq_refund_cases_idempotency_key`, `uq_refund_cases_thread_id`.
- `refund_transactions`: `refund_transactions_pkey`, `ix_refund_transactions_case_id`, `ix_refund_transactions_order_id`, `uq_refund_transactions_idempotency_key`.

### Scale-Out Recommendations
1. **Add Sort/Range Indexes as Row Counts Grow**: `refund_cases` and `human_reviews` currently rely on status/foreign-key indexes; adding `(created_at DESC)` and `(status, created_at DESC)` composite indexes via a future Alembic migration will prevent sequential sorts (`Sort Key: created_at DESC`, currently `0.084 ms` on small tables) once tables exceed tens of thousands of rows.
2. **Multi-Worker / Worker Queue**: Run multiple Uvicorn/Gunicorn workers behind a reverse proxy for horizontal read scaling, and move external-LLM investigation execution to asynchronous workers consuming `workflow_jobs`.
3. **Analytics Caching**: Cache `/api/v1/analytics/*` responses in Redis with short TTLs (10–30 s) if dashboard polling increases.
