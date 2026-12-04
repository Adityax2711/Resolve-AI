/** Server-only BFF helpers for HttpOnly JWT cookie management and backend proxying. */

import crypto from "node:crypto";
import type { NextResponse } from "next/server";
import type { UserProfile, UserRole } from "@/lib/types";

export const ACCESS_COOKIE_NAME = "resolveai_access";
export const REFRESH_COOKIE_NAME = "resolveai_refresh";
export const ROLE_COOKIE_NAME = "resolveai_role";
export const DEFAULT_OPERATOR_ROLE: UserRole = "admin";
export const ALLOWED_OPERATOR_ROLES: readonly UserRole[] = [
  "analyst",
  "reviewer",
  "senior_reviewer",
  "admin",
];

export function resolveOperatorRole(raw?: string | null): UserRole {
  const normalized = raw?.trim().toLowerCase();
  if (normalized && (ALLOWED_OPERATOR_ROLES as readonly string[]).includes(normalized)) {
    return normalized as UserRole;
  }
  return DEFAULT_OPERATOR_ROLE;
}

export function setRoleCookie(response: NextResponse, role: UserRole): void {
  response.cookies.set(ROLE_COOKIE_NAME, role, {
    httpOnly: false,
    sameSite: "lax",
    secure: shouldUseSecureCookies(),
    path: "/",
    maxAge: 30 * 24 * 60 * 60,
  });
}

export function getBackendBaseUrl(): string {
  return (
    process.env.BACKEND_INTERNAL_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://127.0.0.1:8000"
  ).replace(/\/+$/, "");
}

function shouldUseSecureCookies(): boolean {
  if (process.env.COOKIE_SECURE === "true") return true;
  if (process.env.COOKIE_SECURE === "false") return false;
  return process.env.NODE_ENV === "production";
}

export interface BackendTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export function setAuthCookies(
  response: NextResponse,
  tokens: { access_token: string; refresh_token: string; expires_in: number }
): void {
  const secure = shouldUseSecureCookies();
  response.cookies.set(ACCESS_COOKIE_NAME, tokens.access_token, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: tokens.expires_in || 900,
  });
  response.cookies.set(REFRESH_COOKIE_NAME, tokens.refresh_token, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: 7 * 24 * 60 * 60,
  });
}

export function clearAuthCookies(response: NextResponse): void {
  const secure = shouldUseSecureCookies();
  response.cookies.set(ACCESS_COOKIE_NAME, "", {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: 0,
  });
  response.cookies.set(REFRESH_COOKIE_NAME, "", {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: 0,
  });
}

const inflightRefreshes = new Map<string, Promise<BackendTokenResponse | null>>();
const recentRefreshes = new Map<
  string,
  { tokens: BackendTokenResponse; expiresAt: number }
>();

function hashTokenKey(token: string): string {
  return crypto.createHash("sha256").update(token).digest("hex");
}

export async function tryRefreshBackendSession(
  refreshToken: string
): Promise<BackendTokenResponse | null> {
  const key = hashTokenKey(refreshToken);
  const now = Date.now();

  // Prune stale short-lived race cache entries
  for (const [entryKey, entry] of recentRefreshes.entries()) {
    if (entry.expiresAt <= now) {
      recentRefreshes.delete(entryKey);
    }
  }

  const cached = recentRefreshes.get(key);
  if (cached && cached.expiresAt > now) {
    return cached.tokens;
  }

  const existing = inflightRefreshes.get(key);
  if (existing) {
    return existing;
  }

  const promise = (async (): Promise<BackendTokenResponse | null> => {
    try {
      const res = await fetch(`${getBackendBaseUrl()}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
        cache: "no-store",
      });
      if (!res.ok) return null;
      const rotated = (await res.json()) as BackendTokenResponse;
      recentRefreshes.set(key, { tokens: rotated, expiresAt: Date.now() + 5000 });
      return rotated;
    } catch {
      return null;
    } finally {
      inflightRefreshes.delete(key);
    }
  })();

  inflightRefreshes.set(key, promise);
  return promise;
}

export async function parseBackendError(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: unknown };
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : String(item)
        )
        .join("; ");
    }
  } catch {
    // Ignore JSON parse errors
  }
  return `Request failed with status ${res.status}`;
}
