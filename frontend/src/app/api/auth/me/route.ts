import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  ACCESS_COOKIE_NAME,
  clearAuthCookies,
  getBackendBaseUrl,
  REFRESH_COOKIE_NAME,
  setAuthCookies,
  tryRefreshBackendSession,
} from "@/lib/server-auth";
import type { UserProfile } from "@/lib/types";

export async function GET() {
  const cookieStore = await cookies();
  const accessToken = cookieStore.get(ACCESS_COOKIE_NAME)?.value;
  const refreshToken = cookieStore.get(REFRESH_COOKIE_NAME)?.value;

  if (accessToken) {
    try {
      const meRes = await fetch(`${getBackendBaseUrl()}/api/v1/auth/me`, {
        headers: { Authorization: `Bearer ${accessToken}` },
        cache: "no-store",
      });
      if (meRes.ok) {
        const user = (await meRes.json()) as UserProfile;
        return NextResponse.json({ authenticated: true, user }, { status: 200 });
      }
    } catch {
      return NextResponse.json({ detail: "Backend unreachable" }, { status: 503 });
    }
  }

  if (refreshToken) {
    const rotated = await tryRefreshBackendSession(refreshToken);
    if (rotated) {
      const response = NextResponse.json(
        { authenticated: true, user: rotated.user },
        { status: 200 }
      );
      setAuthCookies(response, rotated);
      return response;
    }
  }

  const unauth = NextResponse.json({ authenticated: false, user: null }, { status: 401 });
  clearAuthCookies(unauth);
  return unauth;
}
