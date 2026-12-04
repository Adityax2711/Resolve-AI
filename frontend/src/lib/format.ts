/** Enterprise display formatting utilities (currency minor units, timestamps, roles). */

import type { UserRole } from "@/lib/types";

const ZERO_DECIMAL_CURRENCIES = new Set(["JPY", "KRW", "VND"]);

export function formatMoney(
  amountCents: number | null | undefined,
  currency: string = "USD"
): string {
  if (amountCents === null || amountCents === undefined) {
    return "—";
  }
  const code = (currency || "USD").toUpperCase();
  const decimals = ZERO_DECIMAL_CURRENCIES.has(code) ? 0 : 2;
  const divisor = decimals === 0 ? 1 : 100;
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(amountCents / divisor);
  } catch {
    return `${(amountCents / divisor).toFixed(decimals)} ${code}`;
  }
}

export function parseMajorToMinorUnits(raw: string): number | null {
  const cleaned = raw.trim();
  if (!cleaned) return null;
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  const [whole, frac = ""] = cleaned.split(".");
  const paddedFrac = (frac + "00").slice(0, 2);
  const cents = Number.parseInt(whole, 10) * 100 + Number.parseInt(paddedFrac, 10);
  return Number.isFinite(cents) && cents > 0 ? cents : null;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(d);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const mins = Math.floor(seconds / 60);
  const rem = Math.round(seconds % 60);
  return `${mins}m ${rem}s`;
}

export function formatRoleLabel(role: UserRole | string): string {
  switch (role) {
    case "admin":
      return "Admin";
    case "senior_reviewer":
      return "Senior Reviewer";
    case "reviewer":
      return "Reviewer";
    case "analyst":
      return "Analyst";
    default:
      return role;
  }
}

export function roleAtLeast(role: string | undefined, required: UserRole): boolean {
  const rank: Record<string, number> = {
    analyst: 1,
    reviewer: 2,
    senior_reviewer: 3,
    admin: 4,
  };
  return (rank[role ?? ""] ?? 0) >= rank[required];
}
