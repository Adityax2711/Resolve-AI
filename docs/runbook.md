# ResolveAI — Operations & Incident Runbook

---

## 1. Health & Readiness Diagnostics

| Probe | URL | Expected `200 OK` Payload | Failure Meaning |
| --- | --- | --- | --- |
| **Liveness** | `GET /health` | `{"status":"ok","service":"ResolveAI",...}` | Process unreachable or crashed. |
| **Readiness** | `GET /ready` | `{"status":"ready","checks":{"postgres":"ok","redis":"ok"}}` | `503` if PostgreSQL/`pgvector` extension or Redis ping fails. |
| **Metrics** | `GET /metrics` | Prometheus text metrics | `401` if `METRICS_BEARER_TOKEN` is set and header is missing/invalid. |

---

## 2. Common Failure Scenarios & Remediation

### A. `503 Rate limit service unavailable` on Auth / API Routes
- **Cause**: Redis (`REDIS_URL`) is down, unreachable, or timing out, and `RATE_LIMIT_FALLBACK_MODE=fail_closed` is protecting endpoints rather than silently disabling limits.
- **Triage**:
  1. Check `/ready` -> verify `checks.redis`.
  2. Check Redis health/memory (`redis-cli ping`, `INFO memory`).
  3. Restore Redis connectivity; protected endpoints recover immediately without restarting FastAPI.

### B. `429 Rate limit exceeded. Please retry later.`
- **Cause**: Client exceeded `AUTH_RATE_LIMIT_PER_MINUTE` (default `20/min`) or `API_RATE_LIMIT_PER_MINUTE` (default `120/min`).
- **Triage**:
  1. Inspect `Retry-After` and `X-RateLimit-Reset` response headers.
  2. If many legitimate operators behind a corporate NAT share one IP and hit IP limits before authentication, confirm `TRUSTED_PROXY_CIDRS` matches the reverse proxy subnet so real client IPs resolve accurately (not the proxy's own IP).

### C. Browser Session Immediately Logs Out After Login
- **Cause 1 (Protocol mismatch)**: `COOKIE_SECURE=true` (or `NODE_ENV=production` without `COOKIE_SECURE=false`) while serving the frontend over plain `http://` instead of HTTPS. Browsers drop `Secure` cookies over non-HTTPS origins (except `localhost` in some browsers).
  - *Fix*: Serve production over HTTPS, or set `COOKIE_SECURE=false` ONLY for local HTTP development/testing.
- **Cause 2 (Token reuse revocation)**: Concurrent uncoalesced refresh requests rotated and invalidated the refresh family (`TOKEN_REUSE_DETECTED` in audit logs).
  - *Fix*: Verify requests go through Next.js BFF (`frontend/src/lib/server-auth.ts` coalesces concurrent refreshes automatically) and check audit logs for unexpected external replay.

### D. Startup Crash with `ValidationError` in `staging` / `production`
- **Cause**: `Settings.validate_production_guardrails` blocked startup due to insecure configuration (`DEV_DEFAULT_JWT_SECRET`, `DEBUG=true`, wildcard `CORS_ORIGINS=["*"]`, or `RATE_LIMIT_FALLBACK_MODE=memory`).
- **Fix**: Supply explicit production values via environment variables (see [deployment.md](file:///c:/Users/Aditya%20Raj/OneDrive/Documents/Desktop/Resolve-AI/docs/deployment.md)).

### E. LangGraph Case Stuck in `RUNNING` or Interrupted State
- **Cause**: Transient external LLM timeout or worker crash mid-workflow.
- **Fix**:
  1. Query `GET /api/v1/refunds/{case_id}/status` to inspect `latest_run_status` and `review_status`.
  2. If `failed`, trigger `POST /api/v1/refunds/{case_id}/retry` (`retry_investigation`).
  3. For interrupted `PENDING_HUMAN` cases, submit the human decision via Human Review Center; `approve_review` resumes the exact persisted checkpoint (`langgraph_thread_id`).

---

## 3. Audit Trail Integrity Verification

Run the read-only hash-chain verification check against the database inside `backend/`:
```bash
uv run python -c "import asyncio; from app.core.database import create_engine_and_sessionmaker; from app.services.audit_service import verify_audit_chain;
async def main():
    eng, sf = create_engine_and_sessionmaker()
    async with sf() as s:
        res = await verify_audit_chain(s)
        print(res)
    await eng.dispose()
asyncio.run(main())"
```
If `verify_audit_chain` raises `AuditIntegrityError`, inspect PostgreSQL access logs immediately for any superuser bypass of `trg_audit_logs_append_only`.

---

## 4. JWT Secret Rotation & Rollback Procedure
- **JWT Rotation**: Update `JWT_SECRET_KEY` and restart backend instances (`docker compose -f docker-compose.prod.yml up -d --no-deps backend`). Existing short-lived access tokens (`15m`) expire immediately and operators transparently re-authenticate or refresh via opaque DB-hashed refresh tokens (which remain valid unless revoked).
- **Database Migration Rollback**:
  ```bash
  cd backend
  uv run alembic downgrade -1
  ```
  Always take a PostgreSQL snapshot (`pg_dump`) before downgrading production schemas.
