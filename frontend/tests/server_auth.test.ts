import test from "node:test";
import assert from "node:assert/strict";
import { tryRefreshBackendSession } from "../src/lib/server-auth.ts";

test("tryRefreshBackendSession coalesces concurrent refresh calls for the same token", async () => {
  const originalFetch = globalThis.fetch;
  let fetchCalls = 0;

  globalThis.fetch = (async () => {
    fetchCalls += 1;
    await new Promise((r) => setTimeout(r, 25));
    return new Response(
      JSON.stringify({
        access_token: "new-access-jwt",
        refresh_token: "new-refresh-opaque",
        token_type: "bearer",
        expires_in: 900,
        user: {
          id: "u1",
          email: "analyst@resolveai.dev",
          full_name: "Analyst",
          role: "analyst",
          is_active: true,
        },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  }) as typeof fetch;

  try {
    const [r1, r2, r3] = await Promise.all([
      tryRefreshBackendSession("shared-refresh-token-value-1"),
      tryRefreshBackendSession("shared-refresh-token-value-1"),
      tryRefreshBackendSession("shared-refresh-token-value-1"),
    ]);
    assert.equal(fetchCalls, 1, "Concurrent calls with same refresh token must single-flight");
    assert.equal(r1?.access_token, "new-access-jwt");
    assert.equal(r2?.access_token, "new-access-jwt");
    assert.equal(r3?.refresh_token, "new-refresh-opaque");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
