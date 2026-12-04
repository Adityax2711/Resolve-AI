import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  ACCESS_COOKIE_NAME,
  clearAuthCookies,
  getBackendBaseUrl,
  REFRESH_COOKIE_NAME,
  setAuthCookies,
  tryRefreshBackendSession,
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
  let accessToken = cookieStore.get(ACCESS_COOKIE_NAME)?.value;
  const refreshToken = cookieStore.get(REFRESH_COOKIE_NAME)?.value;

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const rawBody = hasBody ? await request.text() : undefined;

  const sendToBackend = async (token?: string) => {
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    const contentType = request.headers.get("content-type");
    if (contentType) headers["Content-Type"] = contentType;

    return fetch(targetUrl, {
      method: request.method,
      headers,
      body: rawBody,
      cache: "no-store",
    });
  };

  let backendRes: Response;
  try {
    backendRes = await sendToBackend(accessToken);
  } catch {
    return NextResponse.json({ detail: "Backend service unavailable" }, { status: 503 });
  }

  let rotatedTokens: Awaited<ReturnType<typeof tryRefreshBackendSession>> = null;
  if (backendRes.status === 401 && !isSystemRoute && refreshToken) {
    rotatedTokens = await tryRefreshBackendSession(refreshToken);
    if (rotatedTokens) {
      accessToken = rotatedTokens.access_token;
      try {
        backendRes = await sendToBackend(accessToken);
      } catch {
        return NextResponse.json({ detail: "Backend service unavailable" }, { status: 503 });
      }
    }
  }

  const textPayload = await backendRes.text();
  const response = new NextResponse(textPayload, {
    status: backendRes.status,
    headers: {
      "Content-Type": backendRes.headers.get("content-type") || "application/json",
    },
  });

  if (rotatedTokens) {
    setAuthCookies(response, rotatedTokens);
  } else if (backendRes.status === 401 && !isSystemRoute && refreshToken) {
    clearAuthCookies(response);
  }

  return response;
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PATCH = proxyRequest;
export const PUT = proxyRequest;
export const DELETE = proxyRequest;
