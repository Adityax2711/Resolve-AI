"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { MoneyDisplay } from "@/components/ui/money-display";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import { apiFetch } from "@/lib/api-client";
import type { PolicyResponse, PolicySearchResponse } from "@/lib/types";

export default function PoliciesPage() {
  const [queryInput, setQueryInput] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [category, setCategory] = useState("");

  const listQuery = useQuery<PolicyResponse[]>({
    queryKey: ["policies", "list"],
    queryFn: () => apiFetch<PolicyResponse[]>("/api/backend/policies"),
  });

  const isSearching = Boolean(submittedQuery.trim() || category);
  const searchParams = new URLSearchParams({
    q: submittedQuery,
    top_k: "10",
  });
  if (category) searchParams.set("category", category);

  const searchQuery = useQuery<PolicySearchResponse>({
    queryKey: ["policies", "search", submittedQuery, category],
    queryFn: () => apiFetch<PolicySearchResponse>(`/api/backend/policies/search?${searchParams.toString()}`),
    enabled: isSearching,
  });

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittedQuery(queryInput.trim());
  };

  return (
    <AuthenticatedShell
      title="Refund Policy Library"
      subtitle="Active policy rules indexed via PostgreSQL FTS and optional pgvector hybrid search"
    >
      <div className="mx-auto max-w-6xl space-y-5">
        <Card>
          <CardContent className="p-4">
            <form onSubmit={handleSearch} className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <div className="relative md:col-span-2">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#94A3B8]" />
                <Input
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                  placeholder="Search policy keywords (e.g., damaged within 30 days)..."
                  className="pl-8"
                  aria-label="Search policies"
                />
              </div>

              <Select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                aria-label="Filter by policy category"
              >
                <option value="">All Categories</option>
                <option value="damaged">damaged</option>
                <option value="wrong_item">wrong_item</option>
                <option value="missing_item">missing_item</option>
                <option value="late_delivery">late_delivery</option>
                <option value="duplicate_charge">duplicate_charge</option>
                <option value="buyers_remorse">buyers_remorse</option>
              </Select>

              <div className="flex gap-2">
                <Button type="submit" className="flex-1">
                  Search
                </Button>
                {isSearching && (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      setQueryInput("");
                      setSubmittedQuery("");
                      setCategory("");
                    }}
                  >
                    Reset
                  </Button>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

        {isSearching && searchQuery.data && (
          <div className="flex items-center justify-between text-xs text-[#64748B]">
            <span>
              Found <strong className="text-[#0F172A]">{searchQuery.data.results.length}</strong>{" "}
              matching policies
            </span>
            <Badge tone="info">Retrieval Mode: {searchQuery.data.retrieval_mode}</Badge>
          </div>
        )}

        {(listQuery.isLoading || (isSearching && searchQuery.isLoading)) && <LoadingSkeleton rows={5} />}

        {(listQuery.error || searchQuery.error) && (
          <ErrorBanner
            title="Unable to load refund policies"
            message="Verify backend connectivity and analyst permissions."
          />
        )}

        {isSearching && searchQuery.data ? (
          searchQuery.data.results.length === 0 ? (
            <EmptyState
              title="No matching policies"
              description="Try broader keywords or clear the category filter."
            />
          ) : (
            <div className="space-y-3">
              {searchQuery.data.results.map(({ policy, score, passage }) => (
                <PolicyCard key={policy.id} policy={policy} score={score} passage={passage} />
              ))}
            </div>
          )
        ) : (
          listQuery.data && (
            <div className="space-y-3">
              {listQuery.data.map((policy) => (
                <PolicyCard key={policy.id} policy={policy} />
              ))}
            </div>
          )
        )}
      </div>
    </AuthenticatedShell>
  );
}

function PolicyCard({
  policy,
  score,
  passage,
}: {
  policy: PolicyResponse;
  score?: number;
  passage?: string | null;
}) {
  const meta = policy.metadata || {};
  const capCents =
    typeof meta.auto_approve_cap_cents === "number" ? meta.auto_approve_cap_cents : null;

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>{policy.title}</CardTitle>
          <CardDescription>
            <span className="font-mono">{policy.slug}</span> · Version {policy.version}
          </CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone="neutral">{policy.category}</Badge>
          {typeof score === "number" && (
            <Badge tone="info" className="tabular-nums">
              score: {score.toFixed(3)}
            </Badge>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 text-xs">
        {passage && (
          <div className="rounded border border-[#BFDBFE] bg-[#EFF6FF] p-3 text-[#1E3A8A]">
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider">
              Matched Passage
            </div>
            <p>{passage}</p>
          </div>
        )}
        <p className="leading-5 text-[#334155]">{policy.content}</p>
        <div className="flex flex-wrap gap-3 border-t border-[#E2E8F0] pt-2.5 text-[11px] text-[#64748B] tabular-nums">
          <span>
            Max Window: <strong className="text-[#0F172A]">{String(meta.max_days ?? "—")}d</strong>
          </span>
          <span>
            Grace Days: <strong className="text-[#0F172A]">{String(meta.grace_days ?? 0)}d</strong>
          </span>
          <span>
            Auto-Eligible:{" "}
            <strong className="text-[#0F172A]">
              {meta.category_auto_eligible ? "Yes" : "No (Human Required)"}
            </strong>
          </span>
          {capCents !== null && (
            <span>
              Auto Cap: <MoneyDisplay amountCents={capCents} currency="USD" />
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
