"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldLabel, Input } from "@/components/ui/input";
import { ErrorBanner } from "@/components/ui/states";
import { useAuth } from "@/hooks/use-auth";
import { ApiError, apiFetch } from "@/lib/api-client";
import type { UserProfile } from "@/lib/types";

export default function RegisterPage() {
  const router = useRouter();
  const { setAuthenticatedUser } = useAuth();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (password.length < 12) {
      setErrorMsg("Password must be at least 12 characters.");
      return;
    }

    setSubmitting(true);
    try {
      const data = await apiFetch<{ user: UserProfile }>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
        }),
      });
      setAuthenticatedUser(data.user);
      router.replace("/");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Registration failed.");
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
            Create Analyst Account
          </h1>
          <p className="mt-1 text-xs text-[#64748B]">
            Self-registered accounts are provisioned with Analyst permissions only.
          </p>
        </div>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Register</CardTitle>
              <CardDescription>
                Elevated roles (Reviewer, Senior Reviewer, Admin) are assigned by an administrator.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {errorMsg && <ErrorBanner title="Registration Failed" message={errorMsg} />}

              <div>
                <FieldLabel htmlFor="reg-name" required>
                  Full Name
                </FieldLabel>
                <Input
                  id="reg-name"
                  type="text"
                  required
                  minLength={2}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Samira Patel"
                />
              </div>

              <div>
                <FieldLabel htmlFor="reg-email" required>
                  Work Email
                </FieldLabel>
                <Input
                  id="reg-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="samira@company.com"
                />
              </div>

              <div>
                <FieldLabel htmlFor="reg-password" required>
                  Password (minimum 12 characters)
                </FieldLabel>
                <Input
                  id="reg-password"
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 12 characters"
                />
              </div>

              <Button type="submit" className="w-full" loading={submitting}>
                Create Analyst Account
              </Button>
            </form>

            <div className="mt-4 border-t border-[#E2E8F0] pt-4 text-center text-xs text-[#64748B]">
              Already have an account?{" "}
              <Link href="/login" className="font-medium text-[#1D4ED8] hover:underline">
                Sign in
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
