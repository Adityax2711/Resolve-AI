import { NextRequest, NextResponse } from "next/server";
import {
  getBackendBaseUrl,
  parseBackendError,
  setAuthCookies,
  type BackendTokenResponse,
} from "@/lib/server-auth";

export async function POST(request: NextRequest) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload" }, { status: 400 });
  }

  try {
    const backendRes = await fetch(`${getBackendBaseUrl()}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });

    if (!backendRes.ok) {
      const detail = await parseBackendError(backendRes);
      return NextResponse.json({ detail }, { status: backendRes.status });
    }

    const data = (await backendRes.json()) as BackendTokenResponse;
    const response = NextResponse.json({ user: data.user }, { status: 200 });
    setAuthCookies(response, data);
    return response;
  } catch {
    return NextResponse.json({ detail: "Authentication service unavailable" }, { status: 503 });
  }
}
