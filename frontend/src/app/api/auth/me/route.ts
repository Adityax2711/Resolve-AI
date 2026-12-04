import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  clearAuthCookies,
  getBackendBaseUrl,
  parseBackendError,
  resolveOperatorRole,
  ROLE_COOKIE_NAME,
} from "@/lib/server-auth";
import type { UserProfile } from "@/lib/types";

export async function GET() {
  const cookieStore = await cookies();
  const role = resolveOperatorRole(cookieStore.get(ROLE_COOKIE_NAME)?.value);

  let meRes: Response;
  try {
    meRes = await fetch(`${getBackendBaseUrl()}/api/v1/auth/me`, {
      headers: { "X-Operator-Role": role },
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "Backend unreachable" }, { status: 503 });
  }

  if (!meRes.ok) {
    const detail = await parseBackendError(meRes);
    return NextResponse.json({ detail }, { status: meRes.status });
  }

  const user = (await meRes.json()) as UserProfile;
  const response = NextResponse.json({ authenticated: true, user }, { status: 200 });
  clearAuthCookies(response);
  return response;
}
