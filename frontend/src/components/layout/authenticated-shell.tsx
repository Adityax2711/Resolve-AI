"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import { useAuth } from "@/hooks/use-auth";
import { apiFetch } from "@/lib/api-client";
import { formatRoleLabel, roleAtLeast } from "@/lib/format";
import type { HealthResponse, ReadinessResponse, UserProfile, UserRole } from "@/lib/types";

export function AuthenticatedShell({
  title,
  subtitle,
  minRole = "analyst",
  children,
}: {
  title: string;
  subtitle?: string;
  minRole?: UserRole;
  children: ReactNode | ((user: UserProfile) => ReactNode);
}) {
  const { user, authenticated, isLoading, error, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!isLoading && !authenticated && !error) {
      const nextParam = pathname && pathname !== "/" ? `?next=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login${nextParam}`);
    }
  }, [isLoading, authenticated, error, pathname, router]);

  const healthQuery = useQuery<HealthResponse>({
    queryKey: ["system", "health"],
    queryFn: () => apiFetch<HealthResponse>("/api/backend/health"),
    enabled: authenticated,
    staleTime: 60_000,
  });

  const readyQuery = useQuery<ReadinessResponse>({
    queryKey: ["system", "ready"],
    queryFn: () => apiFetch<ReadinessResponse>("/api/backend/ready"),
    enabled: authenticated,
    staleTime: 30_000,
  });

  if (isLoading || (!authenticated && !error)) {
    return (
      <div className="mx-auto max-w-4xl p-10">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }

  if (error || !user) {
    return (
      <div className="mx-auto max-w-lg p-10">
        <ErrorBanner
          title="Unable to verify session"
          message={error instanceof Error ? error.message : "Backend authentication unavailable."}
        />
      </div>
    );
  }

  const permitted = roleAtLeast(user.role, minRole);

  return (
    <AppShell
      title={title}
      subtitle={subtitle}
      user={user}
      health={healthQuery.data}
      readiness={readyQuery.data}
      onLogout={logout}
    >
      {!permitted ? (
        <div className="mx-auto max-w-xl py-8">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Access Restricted</CardTitle>
                <CardDescription>
                  Role &ldquo;{formatRoleLabel(minRole)}&rdquo; or higher is required for this section.
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="text-sm text-[#475569]">
              Your account ({user.email}) is signed in as{" "}
              <span className="font-semibold text-[#0F172A]">{formatRoleLabel(user.role)}</span>.
              Contact an administrator if you require elevated operational permissions.
            </CardContent>
          </Card>
        </div>
      ) : typeof children === "function" ? (
        children(user)
      ) : (
        children
      )}
    </AppShell>
  );
}
