"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles, Wand2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldLabel, Input, Textarea } from "@/components/ui/input";
import { ErrorBanner } from "@/components/ui/states";
import { ApiError, apiFetch } from "@/lib/api-client";
import { parseMajorToMinorUnits } from "@/lib/format";
import type { HealthResponse, InvestigateRefundResponse } from "@/lib/types";

interface AiDemoPreset {
  id: string;
  label: string;
  outcomeHint: string;
  customerEmail: string;
  orderRef: string;
  amountMajor: string;
  reasonText: string;
}

const AI_DEMO_PRESETS: AiDemoPreset[] = [
  {
    id: "auto-approve",
    label: "Auto-Approve ($45)",
    outcomeHint: "Low-risk damaged item within 30d cap",
    customerEmail: "alice.johnson@example.com",
    orderRef: "ORD-10001",
    amountMajor: "45.00",
    reasonText: "My Artisan Ceramic Mug arrived cracked inside the shipping box.",
  },
  {
    id: "human-review",
    label: "Human Review ($320)",
    outcomeHint: "Exceeds $150 auto cap and pauses for human review",
    customerEmail: "marcus.chen@example.com",
    orderRef: "ORD-10002",
    amountMajor: "320.00",
    reasonText: "Studio Wireless Headphones arrived damaged and left earcup has no audio.",
  },
  {
    id: "policy-reject",
    label: "Policy Reject ($75)",
    outcomeHint: "Delivered 50 days ago (outside 30d window)",
    customerEmail: "carlos.vega@example.com",
    orderRef: "ORD-10004",
    amountMajor: "75.00",
    reasonText: "Leather Laptop Sleeve has a broken zipper, requesting a full refund.",
  },
];

function makeIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `dash-${crypto.randomUUID()}`;
  }
  return `dash-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function QuickAiLauncher() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const initialPreset = AI_DEMO_PRESETS[0];

  const [selectedPresetId, setSelectedPresetId] = useState<string>(initialPreset.id);
  const [customerEmail, setCustomerEmail] = useState(initialPreset.customerEmail);
  const [orderRef, setOrderRef] = useState(initialPreset.orderRef);
  const [amountMajor, setAmountMajor] = useState(initialPreset.amountMajor);
  const [reasonText, setReasonText] = useState(initialPreset.reasonText);
  const [validationError, setValidationError] = useState<string | null>(null);

  const healthQuery = useQuery<HealthResponse>({
    queryKey: ["system", "health"],
    queryFn: () => apiFetch<HealthResponse>("/api/backend/health"),
    staleTime: 60_000,
  });

  const runInvestigation = useMutation({
    mutationFn: async (payload: {
      customer_email: string;
      order_ref: string | null;
      reason_text: string;
      requested_amount_cents: number | null;
    }) =>
      apiFetch<InvestigateRefundResponse>("/api/backend/refunds/investigate", {
        method: "POST",
        body: JSON.stringify({
          ...payload,
          currency: "USD",
          priority: "medium",
          idempotency_key: makeIdempotencyKey(),
          is_simulation: false,
        }),
      }),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["analytics"] });
      router.push(`/investigations/${res.case_id}`);
    },
  });

  const applyPreset = (preset: AiDemoPreset) => {
    setSelectedPresetId(preset.id);
    setCustomerEmail(preset.customerEmail);
    setOrderRef(preset.orderRef);
    setAmountMajor(preset.amountMajor);
    setReasonText(preset.reasonText);
    setValidationError(null);
  };

  const handleRun = (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    let amountCents: number | null = null;
    if (amountMajor.trim()) {
      amountCents = parseMajorToMinorUnits(amountMajor);
      if (amountCents === null) {
        setValidationError("Enter a valid positive amount with up to 2 decimal places.");
        return;
      }
    }

    runInvestigation.mutate({
      customer_email: customerEmail.trim(),
      order_ref: orderRef.trim() || null,
      reason_text: reasonText.trim(),
      requested_amount_cents: amountCents,
    });
  };

  const errorMessage =
    validationError ||
    (runInvestigation.error instanceof ApiError
      ? runInvestigation.error.detail
      : runInvestigation.error
        ? "Failed to run AI investigation."
        : null);

  return (
    <Card className="border-rule-2 bg-paper-2">
      <CardHeader>
        <div className="flex items-start gap-3">
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-cool" strokeWidth={1.75} />
          <div>
            <CardTitle>AI Investigation Launcher</CardTitle>
            <CardDescription className="mt-1">
              Run the 9-node LangGraph classifier, policy lookup, risk scoring, and deterministic authorization gate.
            </CardDescription>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="info">LLM: {healthQuery.data?.llm_provider ?? "active"}</Badge>
          <Badge tone="neutral">
            Retrieval: {healthQuery.data?.retrieval_mode ?? "postgres_fts"}
          </Badge>
          <Link
            href="/investigations/new"
            className="ml-1 text-xs font-medium text-ink-2 underline decoration-rule-2 hover:text-accent"
          >
            Open full intake form
          </Link>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-muted">Sample AI scenarios:</span>
          {AI_DEMO_PRESETS.map((preset) => {
            const active = selectedPresetId === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => applyPreset(preset)}
                title={preset.outcomeHint}
                className={`console-btn console-hit rounded-md border px-2.5 py-1.5 text-xs font-medium ${
                  active
                    ? "border-cool bg-cool-soft text-cool"
                    : "border-rule-2 bg-paper-3 text-ink-2 hover:bg-paper-2 hover:text-ink"
                }`}
              >
                {preset.label}
              </button>
            );
          })}
          <span className="text-xs text-muted">
            {AI_DEMO_PRESETS.find((p) => p.id === selectedPresetId)?.outcomeHint}
          </span>
        </div>

        {errorMessage && <ErrorBanner title="Investigation Error" message={errorMessage} />}

        <form onSubmit={handleRun} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <FieldLabel htmlFor="quick-ai-email" required>
                Customer Email
              </FieldLabel>
              <Input
                id="quick-ai-email"
                type="email"
                required
                value={customerEmail}
                onChange={(e) => setCustomerEmail(e.target.value)}
                placeholder="alice.johnson@example.com"
              />
            </div>

            <div>
              <FieldLabel htmlFor="quick-ai-order">Order Reference</FieldLabel>
              <Input
                id="quick-ai-order"
                type="text"
                value={orderRef}
                onChange={(e) => setOrderRef(e.target.value)}
                placeholder="ORD-10001"
                className="measured"
              />
            </div>

            <div>
              <FieldLabel htmlFor="quick-ai-amount">Requested Amount (USD)</FieldLabel>
              <Input
                id="quick-ai-amount"
                type="text"
                inputMode="decimal"
                value={amountMajor}
                onChange={(e) => setAmountMajor(e.target.value)}
                placeholder="45.00"
                className="measured"
              />
            </div>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <FieldLabel htmlFor="quick-ai-reason" required>
                Customer Complaint (Analyzed by AI)
              </FieldLabel>
              <Textarea
                id="quick-ai-reason"
                required
                minLength={5}
                rows={2}
                value={reasonText}
                onChange={(e) => setReasonText(e.target.value)}
                placeholder="Describe the refund issue"
              />
            </div>

            <Button type="submit" loading={runInvestigation.isPending} className="shrink-0">
              <Wand2 className="h-4 w-4" />
              Run AI Investigation
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
