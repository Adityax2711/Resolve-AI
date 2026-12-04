import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  ACCESS_COOKIE_NAME,
  getBackendBaseUrl,
  REFRESH_COOKIE_NAME,
  setAuthCookies,
  tryRefreshBackendSession,
} from "@/lib/server-auth";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ caseId: string }> }
) {
  const { caseId } = await context.params;
  const targetUrl = `${getBackendBaseUrl()}/api/v1/refunds/${encodeURIComponent(caseId)}/events${request.nextUrl.search}`;

  const cookieStore = await cookies();
  let accessToken = cookieStore.get(ACCESS_COOKIE_NAME)?.value;
  const refreshToken = cookieStore.get(REFRESH_COOKIE_NAME)?.value;

  const connectSse = (token?: string) =>
    fetch(targetUrl, {
      method: "GET",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      cache: "no-store",
    });

  let backendRes: Response;
  try {
    backendRes = await connectSse(accessToken);
  } catch {
    return NextResponse.json({ detail: "SSE upstream unavailable" }, { status: 503 });
  }

  let rotatedTokens: Awaited<ReturnType<typeof tryRefreshBackendSession>> = null;
  if (backendRes.status === 401 && refreshToken) {
    rotatedTokens = await tryRefreshBackendSession(refreshToken);
    if (rotatedTokens) {
      accessToken = rotatedTokens.access_token;
      try {
        backendRes = await connectSse(accessToken);
      } catch {
        return NextResponse.json({ detail: "SSE upstream unavailable" }, { status: 503 });
      }
    }
  }

  if (!backendRes.ok || !backendRes.body) {
    const errText = await backendRes.text();
    return new NextResponse(errText || JSON.stringify({ detail: "SSE connection failed" }), {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const response = new NextResponse(backendRes.body, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });

  if (rotatedTokens) {
    setAuthCookies(response, rotatedTokens);
  }

  return response;
}
