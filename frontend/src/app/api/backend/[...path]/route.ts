import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  getBackendBaseUrl,
  resolveOperatorRole,
  ROLE_COOKIE_NAME,
} from "@/lib/server-auth";

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const joined = path.join("/");
  const isSystemRoute = joined === "health" || joined === "ready";
  const targetPath = isSystemRoute ? `/${joined}` : `/api/v1/${joined}`;
  const targetUrl = `${getBackendBaseUrl()}${targetPath}${request.nextUrl.search}`;

  const cookieStore = await cookies();
  const role = resolveOperatorRole(cookieStore.get(ROLE_COOKIE_NAME)?.value);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const rawBody = hasBody ? await request.text() : undefined;

  const headers: Record<string, string> = {
    "X-Operator-Role": role,
  };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;

  let backendRes: Response;
  try {
    backendRes = await fetch(targetUrl, {
      method: request.method,
      headers,
      body: rawBody,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "Backend service unavailable" }, { status: 503 });
  }

  const textPayload = await backendRes.text();
  return new NextResponse(textPayload, {
    status: backendRes.status,
    headers: {
      "Content-Type": backendRes.headers.get("content-type") || "application/json",
    },
  });
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PATCH = proxyRequest;
export const PUT = proxyRequest;
export const DELETE = proxyRequest;
