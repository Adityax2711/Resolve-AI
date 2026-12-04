"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useCallback } from "react";
import { ApiError, apiFetch } from "@/lib/api-client";
import type { AuthSessionState, UserProfile } from "@/lib/types";

export function useAuth() {
  const queryClient = useQueryClient();
  const router = useRouter();

  const sessionQuery = useQuery<AuthSessionState>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        return await apiFetch<AuthSessionState>("/api/auth/me");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          return { authenticated: false, user: null };
        }
        throw err;
      }
    },
    staleTime: 30_000,
    retry: false,
  });

  const logout = useCallback(async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } finally {
      queryClient.clear();
      router.replace("/login");
    }
  }, [queryClient, router]);

  const setAuthenticatedUser = useCallback(
    (user: UserProfile) => {
      queryClient.setQueryData<AuthSessionState>(["auth", "me"], {
        authenticated: true,
        user,
      });
    },
    [queryClient]
  );

  return {
    user: sessionQuery.data?.user ?? null,
    authenticated: Boolean(sessionQuery.data?.authenticated && sessionQuery.data?.user),
    isLoading: sessionQuery.isLoading,
    error: sessionQuery.error,
    logout,
    setAuthenticatedUser,
  };
}
