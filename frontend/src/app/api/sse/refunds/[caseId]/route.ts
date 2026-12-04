import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  getBackendBaseUrl,
  resolveOperatorRole,
  ROLE_COOKIE_NAME,
} from "@/lib/server-auth";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ caseId: string }> }
) {
  const { caseId } = await context.params;
  const targetUrl = `${getBackendBaseUrl()}/api/v1/refunds/${encodeURIComponent(caseId)}/events${request.nextUrl.search}`;

  const cookieStore = await cookies();
  const role = resolveOperatorRole(cookieStore.get(ROLE_COOKIE_NAME)?.value);

  let backendRes: Response;
  try {
    backendRes = await fetch(targetUrl, {
      method: "GET",
      headers: { "X-Operator-Role": role },
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "SSE upstream unavailable" }, { status: 503 });
  }

  if (!backendRes.ok || !backendRes.body) {
    const errText = await backendRes.text();
    return new NextResponse(errText || JSON.stringify({ detail: "SSE connection failed" }), {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  return new NextResponse(backendRes.body, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
