import { NextRequest, NextResponse } from "next/server";
import {
  getBackendBaseUrl,
  parseBackendError,
  setAuthCookies,
  type BackendTokenResponse,
} from "@/lib/server-auth";

export async function POST(request: NextRequest) {
  let body: Record<string, unknown>;
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload" }, { status: 400 });
  }

  // Never allow client-supplied role fields during public registration
  const sanitizedPayload = {
    email: body.email,
    full_name: body.full_name,
    password: body.password,
  };

  try {
    const backendRes = await fetch(`${getBackendBaseUrl()}/api/v1/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sanitizedPayload),
      cache: "no-store",
    });

    if (!backendRes.ok) {
      const detail = await parseBackendError(backendRes);
      return NextResponse.json({ detail }, { status: backendRes.status });
    }

    const data = (await backendRes.json()) as BackendTokenResponse;
    const response = NextResponse.json({ user: data.user }, { status: 201 });
    setAuthCookies(response, data);
    return response;
  } catch {
    return NextResponse.json({ detail: "Registration service unavailable" }, { status: 503 });
  }
}
