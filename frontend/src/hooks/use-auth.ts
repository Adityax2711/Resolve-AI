"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { apiFetch } from "@/lib/api-client";
import type { AuthSessionState, UserRole } from "@/lib/types";

export function useAuth() {
  const queryClient = useQueryClient();

  const sessionQuery = useQuery<AuthSessionState>({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthSessionState>("/api/auth/me"),
    staleTime: 30_000,
    retry: false,
  });

  const roleMutation = useMutation({
    mutationFn: async (role: UserRole) =>
      apiFetch<AuthSessionState>("/api/auth/role", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role }),
      }),
    onSuccess: async (nextSession) => {
      queryClient.setQueryData<AuthSessionState>(["auth", "me"], nextSession);
      await queryClient.invalidateQueries({
        predicate: (q) => q.queryKey[0] !== "auth",
      });
    },
  });

  const switchRole = useCallback(
    async (role: UserRole) => {
      await roleMutation.mutateAsync(role);
    },
    [roleMutation]
  );

  return {
    user: sessionQuery.data?.user ?? null,
    authenticated: Boolean(sessionQuery.data?.authenticated && sessionQuery.data?.user),
    isLoading: sessionQuery.isLoading,
    error: sessionQuery.error,
    isSwitchingRole: roleMutation.isPending,
    switchRole,
  };
}
