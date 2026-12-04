import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  ACCESS_COOKIE_NAME,
  clearAuthCookies,
  getBackendBaseUrl,
  REFRESH_COOKIE_NAME,
} from "@/lib/server-auth";

export async function POST() {
  const cookieStore = await cookies();
  const accessToken = cookieStore.get(ACCESS_COOKIE_NAME)?.value;
  const refreshToken = cookieStore.get(REFRESH_COOKIE_NAME)?.value;

  if (accessToken) {
    try {
      await fetch(`${getBackendBaseUrl()}/api/v1/auth/logout`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify({
          refresh_token: refreshToken ?? null,
          revoke_all_sessions: false,
        }),
        cache: "no-store",
      });
    } catch {
      // Clear local cookies even if backend logout call fails
    }
  }

  const response = NextResponse.json({ status: "logged_out" }, { status: 200 });
  clearAuthCookies(response);
  return response;
}
