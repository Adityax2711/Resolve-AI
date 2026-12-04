import assert from "node:assert/strict";

const FRONTEND_URL = process.env.FRONTEND_URL || "http://127.0.0.1:3000";

function extractCookieJar(setCookieHeaders, existingJar = {}) {
  const jar = { ...existingJar };
  for (const raw of setCookieHeaders) {
    const [pair] = raw.split(";");
    const eqIdx = pair.indexOf("=");
    if (eqIdx <= 0) continue;
    const name = pair.slice(0, eqIdx).trim();
    const val = pair.slice(eqIdx + 1).trim();
    if (!val) {
      delete jar[name];
    } else {
      jar[name] = val;
    }
  }
  return jar;
}

function cookieHeader(jar) {
  return Object.entries(jar)
    .map(([k, v]) => `${k}=${v}`)
    .join("; ");
}

async function run() {
  // 1. Login page reachable
  const loginPage = await fetch(`${FRONTEND_URL}/login`);
  assert.equal(loginPage.status, 200, "GET /login must return 200");

  // 2. BFF login sets HttpOnly cookies and omits raw tokens from JSON body
  const loginRes = await fetch(`${FRONTEND_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: "reviewer@resolveai.dev",
      password: "ResolveAI-Dev-2026!",
    }),
  });
  assert.equal(loginRes.status, 200, "POST /api/auth/login must return 200");
  const loginJson = await loginRes.json();
  assert.equal(loginJson.user.role, "reviewer");
  assert.equal(loginJson.access_token, undefined, "Raw access_token must not be returned to client JS");
  assert.equal(loginJson.refresh_token, undefined, "Raw refresh_token must not be returned to client JS");

  const setCookies = loginRes.headers.getSetCookie();
  assert.ok(setCookies.some((c) => c.startsWith("resolveai_access=") && c.toLowerCase().includes("httponly")));
  assert.ok(setCookies.some((c) => c.startsWith("resolveai_refresh=") && c.toLowerCase().includes("httponly")));
  let jar = extractCookieJar(setCookies);

  // 3. /api/auth/me works with HttpOnly cookie
  const meRes = await fetch(`${FRONTEND_URL}/api/auth/me`, {
    headers: { Cookie: cookieHeader(jar) },
  });
  assert.equal(meRes.status, 200);
  const meJson = await meRes.json();
  assert.equal(meJson.authenticated, true);
  assert.equal(meJson.user.email, "reviewer@resolveai.dev");

  // 4. /api/auth/refresh rotates HttpOnly cookies
  const refRes = await fetch(`${FRONTEND_URL}/api/auth/refresh`, {
    method: "POST",
    headers: { Cookie: cookieHeader(jar) },
  });
  assert.equal(refRes.status, 200);
  jar = extractCookieJar(refRes.headers.getSetCookie(), jar);

  // 5. Authenticated BFF proxy calls to real Phase 1-3 endpoints
  for (const path of [
    "/api/backend/health",
    "/api/backend/ready",
    "/api/backend/analytics/overview",
    "/api/backend/refunds?limit=5&offset=0",
    "/api/backend/policies",
    "/api/backend/reviews?limit=5&offset=0",
  ]) {
    const r = await fetch(`${FRONTEND_URL}${path}`, {
      headers: { Cookie: cookieHeader(jar) },
    });
    assert.equal(r.status, 200, `Expected 200 for ${path}, got ${r.status}`);
  }

  // 6. RBAC enforcement: reviewer cannot access /api/backend/admin/users
  const forbiddenAdmin = await fetch(`${FRONTEND_URL}/api/backend/admin/users`, {
    headers: { Cookie: cookieHeader(jar) },
  });
  assert.equal(forbiddenAdmin.status, 403, "Reviewer must receive 403 on admin endpoint");

  // 7. Submit live refund investigation and stream real SSE snapshot through BFF
  const invRes = await fetch(`${FRONTEND_URL}/api/backend/refunds/investigate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Cookie: cookieHeader(jar),
    },
    body: JSON.stringify({
      customer_email: "alice.johnson@example.com",
      order_ref: "ORD-10001",
      reason_text: "Ceramic mug arrived damaged in transit.",
      requested_amount_cents: 4500,
      currency: "USD",
      priority: "medium",
      is_simulation: true,
    }),
  });
  assert.equal(invRes.status, 201, "POST /api/backend/refunds/investigate must return 201");
  const invJson = await invRes.json();
  assert.ok(invJson.case_id);

  const sseRes = await fetch(
    `${FRONTEND_URL}/api/sse/refunds/${invJson.case_id}?max_events=1`,
    { headers: { Cookie: cookieHeader(jar) } }
  );
  assert.equal(sseRes.status, 200);
  assert.ok(sseRes.headers.get("content-type")?.startsWith("text/event-stream"));
  const sseText = await sseRes.text();
  assert.ok(sseText.includes("event: snapshot"), `Expected snapshot SSE event, got: ${sseText}`);

  // 8. Logout clears cookies
  const outRes = await fetch(`${FRONTEND_URL}/api/auth/logout`, {
    method: "POST",
    headers: { Cookie: cookieHeader(jar) },
  });
  assert.equal(outRes.status, 200);
  jar = extractCookieJar(outRes.headers.getSetCookie(), jar);
  assert.equal(jar.resolveai_access, undefined);
  assert.equal(jar.resolveai_refresh, undefined);

  console.log("ALL LIVE FULL-STACK BFF + SSE + RBAC E2E CHECKS PASSED");
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
