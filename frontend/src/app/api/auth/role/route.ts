import { NextRequest, NextResponse } from "next/server";
import {
  ALLOWED_OPERATOR_ROLES,
  clearAuthCookies,
  getBackendBaseUrl,
  parseBackendError,
  setRoleCookie,
} from "@/lib/server-auth";
import type { UserProfile, UserRole } from "@/lib/types";

export async function POST(request: NextRequest) {
  let body: { role?: string };
  try {
    body = (await request.json()) as { role?: string };
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload" }, { status: 400 });
  }

  const candidate = body.role?.trim().toLowerCase() ?? "";
  if (!(ALLOWED_OPERATOR_ROLES as readonly string[]).includes(candidate)) {
    return NextResponse.json({ detail: "Invalid operator role" }, { status: 400 });
  }
  const role = candidate as UserRole;

  let meRes: Response;
  try {
    meRes = await fetch(`${getBackendBaseUrl()}/api/v1/auth/me`, {
      headers: { "X-Operator-Role": role },
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "Backend service unavailable" }, { status: 503 });
  }

  if (!meRes.ok) {
    const detail = await parseBackendError(meRes);
    return NextResponse.json({ detail }, { status: meRes.status });
  }

  const user = (await meRes.json()) as UserProfile;
  const response = NextResponse.json({ authenticated: true, user }, { status: 200 });
  setRoleCookie(response, role);
  clearAuthCookies(response);
  return response;
}
