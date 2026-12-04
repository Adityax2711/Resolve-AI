"use client";

import {
  Activity,
  BookOpen,
  ClipboardCheck,
  FileSearch,
  FolderKanban,
  Plus,
  ShieldCheck,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRoleLabel, roleAtLeast } from "@/lib/format";
import type { HealthResponse, ReadinessResponse, UserProfile, UserRole } from "@/lib/types";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  minRole: UserRole;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Operations Overview", href: "/", icon: Activity, minRole: "analyst" },
  { label: "Case Directory", href: "/cases", icon: FolderKanban, minRole: "analyst" },
  { label: "New Investigation", href: "/investigations/new", icon: FileSearch, minRole: "analyst" },
  { label: "Human Review Center", href: "/reviews", icon: ClipboardCheck, minRole: "reviewer" },
  { label: "Policy Library", href: "/policies", icon: BookOpen, minRole: "analyst" },
  { label: "Audit Trail", href: "/audit-logs", icon: ShieldCheck, minRole: "senior_reviewer" },
  { label: "User Administration", href: "/admin/users", icon: Users, minRole: "admin" },
];

const ROLE_OPTIONS: { value: UserRole; label: string }[] = [
  { value: "admin", label: "Admin" },
  { value: "senior_reviewer", label: "Senior Reviewer" },
  { value: "reviewer", label: "Reviewer" },
  { value: "analyst", label: "Analyst" },
];

export function AppShell({
  title,
  subtitle,
  user,
  health,
  readiness,
  onRoleChange,
  isSwitchingRole = false,
  children,
}: {
  title: string;
  subtitle?: string;
  user: UserProfile | null;
  health?: HealthResponse | null;
  readiness?: ReadinessResponse | null;
  onRoleChange?: (role: UserRole) => void;
  isSwitchingRole?: boolean;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [quickCaseId, setQuickCaseId] = useState("");

  const visibleNav = NAV_ITEMS.filter((item) => roleAtLeast(user?.role ?? "analyst", item.minRole));

  const handleJump = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = quickCaseId.trim();
    if (!trimmed) return;
    router.push(`/investigations/${encodeURIComponent(trimmed)}`);
    setQuickCaseId("");
  };

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      {/* Left Navigation Rail */}
      <aside className="flex w-60 shrink-0 flex-col bg-[#0F172A] text-[#F8FAFC]">
        <div className="flex h-14 items-center justify-between border-b border-[#1E293B] px-4">
          <Link href="/" className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded bg-[#1D4ED8] text-xs font-bold tracking-tight text-white">
              RA
            </span>
            <span className="text-sm font-semibold tracking-tight">ResolveAI</span>
          </Link>
          <span className="rounded bg-[#1E293B] px-1.5 py-0.5 font-mono text-[10px] text-[#94A3B8]">
            {health?.environment ?? "ops"}
          </span>
        </div>

        <nav aria-label="Primary navigation" className="flex-1 space-y-0.5 px-2.5 py-4">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-[13px] font-medium transition-colors ${
                  active
                    ? "bg-[#1E293B] text-white"
                    : "text-[#94A3B8] hover:bg-[#1E293B]/60 hover:text-[#F8FAFC]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" strokeWidth={1.6} />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-[#1E293B] p-3 text-xs">
          {health && (
            <div className="mb-3 rounded bg-[#1E293B]/70 px-2.5 py-2 text-[11px] text-[#94A3B8]">
              <div className="flex justify-between">
                <span>LLM</span>
                <span className="font-mono text-[#E2E8F0]">{health.llm_provider}</span>
              </div>
              <div className="mt-0.5 flex justify-between">
                <span>Retrieval</span>
                <span className="font-mono text-[#E2E8F0]">{health.retrieval_mode}</span>
              </div>
            </div>
          )}

          {user && (
            <div className="min-w-0">
              <div className="truncate font-medium text-[#F8FAFC]">{user.full_name}</div>
              <div className="truncate text-[11px] text-[#94A3B8]">
                {formatRoleLabel(user.role)}
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-[#E2E8F0] bg-white px-6">
          <div className="min-w-0">
            <h1 className="truncate text-base font-semibold tracking-[-0.015em] text-[#0F172A]">
              {title}
            </h1>
            {subtitle && <p className="truncate text-xs text-[#64748B]">{subtitle}</p>}
          </div>

          <div className="flex items-center gap-3">
            <form onSubmit={handleJump} className="hidden md:flex items-center gap-1.5">
              <input
                type="text"
                value={quickCaseId}
                onChange={(e) => setQuickCaseId(e.target.value)}
                placeholder="Jump to Case UUID..."
                aria-label="Jump to Case UUID"
                className="h-8 w-48 rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-2.5 text-xs text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
              />
            </form>

            {user && (
              <div className="flex items-center gap-1.5">
                <label
                  htmlFor="operator-role-select"
                  className="hidden sm:inline text-xs font-medium text-[#64748B]"
                >
                  Role
                </label>
                <select
                  id="operator-role-select"
                  aria-label="Switch operator role"
                  value={user.role}
                  disabled={isSwitchingRole || !onRoleChange}
                  onChange={(e) => onRoleChange?.(e.target.value as UserRole)}
                  className="h-8 rounded-md border border-[#CBD5E1] bg-[#F8FAFC] px-2 text-xs font-medium text-[#0F172A] focus:border-[#1D4ED8] focus:bg-white focus:outline-none disabled:opacity-60"
                >
                  {ROLE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {readiness && (
              <Badge tone={readiness.status === "ready" ? "success" : "critical"}>
                Backend: {readiness.status}
              </Badge>
            )}

            <Link href="/investigations/new">
              <Button size="sm">
                <Plus className="h-3.5 w-3.5" />
                New Investigation
              </Button>
            </Link>
          </div>
        </header>

        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
