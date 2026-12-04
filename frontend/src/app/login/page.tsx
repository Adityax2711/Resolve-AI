"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldLabel, Input } from "@/components/ui/input";
import { ErrorBanner } from "@/components/ui/states";
import { useAuth } from "@/hooks/use-auth";
import { ApiError, apiFetch } from "@/lib/api-client";
import type { UserProfile } from "@/lib/types";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { setAuthenticatedUser } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const data = await apiFetch<{ user: UserProfile }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuthenticatedUser(data.user);
      const next = searchParams.get("next");
      router.replace(next && next.startsWith("/") ? next : "/");
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.detail : "Unable to sign in. Verify backend connectivity."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] px-4 py-12">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto flex h-9 w-9 items-center justify-center rounded bg-[#0F172A] text-xs font-bold text-white">
            RA
          </div>
          <h1 className="mt-3 text-xl font-semibold tracking-tight text-[#0F172A]">
            ResolveAI Operations Console
          </h1>
          <p className="mt-1 text-xs text-[#64748B]">
            Sign in with your operator credentials to access refund investigations.
          </p>
        </div>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Operator Sign In</CardTitle>
              <CardDescription>
                Sessions use HttpOnly cookies with automatic token rotation.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {errorMsg && <ErrorBanner title="Authentication Failed" message={errorMsg} />}

              <div>
                <FieldLabel htmlFor="login-email" required>
                  Work Email
                </FieldLabel>
                <Input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator@company.com"
                />
              </div>

              <div>
                <FieldLabel htmlFor="login-password" required>
                  Password
                </FieldLabel>
                <Input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                />
              </div>

              <Button type="submit" className="w-full" loading={submitting}>
                Sign In
              </Button>
            </form>

            <div className="mt-4 border-t border-[#E2E8F0] pt-4 text-center text-xs text-[#64748B]">
              Need an analyst account?{" "}
              <Link href="/register" className="font-medium text-[#1D4ED8] hover:underline">
                Register here
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#F8FAFC]" />}>
      <LoginForm />
    </Suspense>
  );
}
