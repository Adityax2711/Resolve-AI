import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  clearAuthCookies,
  REFRESH_COOKIE_NAME,
  setAuthCookies,
  tryRefreshBackendSession,
} from "@/lib/server-auth";

export async function POST() {
  const cookieStore = await cookies();
  const refreshToken = cookieStore.get(REFRESH_COOKIE_NAME)?.value;
  if (!refreshToken) {
    const res = NextResponse.json({ detail: "No refresh session" }, { status: 401 });
    clearAuthCookies(res);
    return res;
  }

  const rotated = await tryRefreshBackendSession(refreshToken);
  if (!rotated) {
    const res = NextResponse.json({ detail: "Session expired" }, { status: 401 });
    clearAuthCookies(res);
    return res;
  }

  const response = NextResponse.json({ user: rotated.user }, { status: 200 });
  setAuthCookies(response, rotated);
  return response;
}
