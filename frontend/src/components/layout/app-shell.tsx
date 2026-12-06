"use client";

import {
  Activity,
  BookOpen,
  ClipboardCheck,
  FileSearch,
  FolderKanban,
  Menu,
  Plus,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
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
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const visibleNav = NAV_ITEMS.filter((item) => roleAtLeast(user?.role ?? "analyst", item.minRole));

  useEffect(() => {
    if (!mobileNavOpen) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileNavOpen(false);
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [mobileNavOpen]);

  const handleJump = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = quickCaseId.trim();
    if (!trimmed) return;
    router.push(`/investigations/${encodeURIComponent(trimmed)}`);
    setQuickCaseId("");
  };

  return (
    <div className="flex min-h-screen bg-paper text-ink">
      {mobileNavOpen && (
        <button
          type="button"
          aria-label="Close navigation overlay"
          onClick={() => setMobileNavOpen(false)}
          className="fixed inset-0 z-30 bg-paper-3/80 lg:hidden"
        />
      )}

      {/* Left Graphite Instrument Rail (Drawer below 60rem / 1024px) */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col border-r border-rule bg-paper-3 text-ink transition-transform duration-200 ease-out lg:static lg:translate-x-0 ${
          mobileNavOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-rule px-4">
          <Link
            href="/"
            aria-label="ResolveAI home"
            onClick={() => setMobileNavOpen(false)}
            className="flex items-center gap-2.5"
          >
            <span className="measured flex h-7 w-7 items-center justify-center rounded border border-rule-2 bg-paper-2 text-xs font-medium text-accent">
              RA
            </span>
            <span className="text-sm font-medium tracking-[-0.02em] text-ink">ResolveAI</span>
          </Link>

          <div className="flex items-center gap-2">
            <span className="measured rounded border border-rule bg-paper-2 px-1.5 py-0.5 text-[11px] text-cool">
              {health?.environment ?? "ops"}
            </span>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              aria-label="Close navigation"
              className="console-btn rounded p-1 text-muted hover:bg-paper-2 hover:text-ink lg:hidden"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-2.5 py-4">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileNavOpen(false)}
                className={`console-btn flex items-center gap-2.5 rounded-md border-l-2 px-3 py-2 text-sm font-medium ${
                  active
                    ? "border-accent bg-paper-2 text-ink"
                    : "border-transparent text-muted hover:bg-paper-2/60 hover:text-ink-2"
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${active ? "text-accent" : "text-muted"}`}
                  strokeWidth={1.6}
                />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-rule p-3 text-xs">
          {health && (
            <dl className="mb-3 space-y-1.5 rounded-md border border-rule bg-paper-2 px-3 py-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted">LLM</dt>
                <dd className="measured text-cool">{health.llm_provider}</dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted">Retrieval</dt>
                <dd className="measured text-cool">{health.retrieval_mode}</dd>
              </div>
            </dl>
          )}

          {user && (
            <div className="min-w-0 px-1">
              <div className="truncate font-medium text-ink">{user.full_name}</div>
              <div className="truncate text-xs text-accent">
                {formatRoleLabel(user.role)}
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-3 border-b border-rule bg-paper px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
              aria-expanded={mobileNavOpen}
              className="console-btn console-hit rounded-md border border-rule-2 bg-paper-2 p-2 text-ink hover:bg-paper-3 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-medium tracking-[-0.02em] text-ink">
                {title}
              </h1>
              {subtitle && <p className="hidden truncate text-xs text-muted sm:block">{subtitle}</p>}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 sm:gap-3">
            <form onSubmit={handleJump} className="hidden items-center xl:flex">
              <input
                type="text"
                value={quickCaseId}
                onChange={(e) => setQuickCaseId(e.target.value)}
                placeholder="Jump to Case UUID"
                aria-label="Jump to Case UUID"
                className="console-input measured h-9 w-48 rounded-md px-2.5 text-xs"
              />
            </form>

            {user && (
              <div className="flex items-center gap-1.5">
                <label
                  htmlFor="operator-role-select"
                  className="hidden text-xs font-medium text-muted sm:inline"
                >
                  Role
                </label>
                <select
                  id="operator-role-select"
                  aria-label="Switch operator role"
                  value={user.role}
                  disabled={isSwitchingRole || !onRoleChange}
                  onChange={(e) => onRoleChange?.(e.target.value as UserRole)}
                  className="console-input h-9 rounded-md px-2.5 text-xs font-medium text-ink disabled:opacity-55"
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
                <span className="hidden sm:inline">New Investigation</span>
                <span className="sm:hidden">Investigate</span>
              </Button>
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
