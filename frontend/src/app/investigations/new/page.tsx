"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldLabel, Input, Select, Textarea } from "@/components/ui/input";
import { ErrorBanner } from "@/components/ui/states";
import { ApiError, apiFetch } from "@/lib/api-client";
import { parseMajorToMinorUnits } from "@/lib/format";
import type { InvestigateRefundResponse } from "@/lib/types";

function makeIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `inv-${crypto.randomUUID()}`;
  }
  return `inv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function NewInvestigationPage() {
  const router = useRouter();
  const [customerEmail, setCustomerEmail] = useState("");
  const [orderRef, setOrderRef] = useState("");
  const [reasonText, setReasonText] = useState("");
  const [amountMajor, setAmountMajor] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [priority, setPriority] = useState<"low" | "medium" | "high" | "critical">("medium");
  const [idempotencyKey, setIdempotencyKey] = useState("");
  const [isSimulation, setIsSimulation] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    let amountCents: number | null = null;
    if (amountMajor.trim()) {
      amountCents = parseMajorToMinorUnits(amountMajor);
      if (amountCents === null) {
        setErrorMsg("Enter a valid positive amount with up to 2 decimal places (e.g. 45.00).");
        return;
      }
    }

    setSubmitting(true);
    try {
      const effectiveKey = idempotencyKey.trim() || makeIdempotencyKey();
      const res = await apiFetch<InvestigateRefundResponse>("/api/backend/refunds/investigate", {
        method: "POST",
        body: JSON.stringify({
          customer_email: customerEmail.trim(),
          order_ref: orderRef.trim() || null,
          reason_text: reasonText.trim(),
          requested_amount_cents: amountCents,
          currency: currency.toUpperCase(),
          priority,
          idempotency_key: effectiveKey,
          is_simulation: isSimulation,
        }),
      });
      router.push(`/investigations/${res.case_id}`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Failed to start refund investigation.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthenticatedShell
      title="New Refund Investigation"
      subtitle="Submit a refund claim into the 9-node LangGraph investigation & deterministic gate"
    >
      <div className="mx-auto max-w-3xl">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Investigation Intake</CardTitle>
              <CardDescription>
                AI classifies and recommends; deterministic Python rules exclusively control simulated refund execution.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {errorMsg && <ErrorBanner title="Submission Rejected" message={errorMsg} />}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <FieldLabel htmlFor="inv-email" required>
                    Customer Email
                  </FieldLabel>
                  <Input
                    id="inv-email"
                    type="email"
                    required
                    value={customerEmail}
                    onChange={(e) => setCustomerEmail(e.target.value)}
                    placeholder="alice.johnson@example.com"
                  />
                </div>

                <div>
                  <FieldLabel htmlFor="inv-order">Order Reference</FieldLabel>
                  <Input
                    id="inv-order"
                    type="text"
                    value={orderRef}
                    onChange={(e) => setOrderRef(e.target.value)}
                    placeholder="ORD-10001"
                    className="measured"
                  />
                </div>
              </div>

              <div>
                <FieldLabel htmlFor="inv-reason" required>
                  Customer Complaint / Refund Reason
                </FieldLabel>
                <Textarea
                  id="inv-reason"
                  required
                  minLength={5}
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  placeholder="Describe the issue (e.g., damaged item on arrival, wrong SKU, missing part)"
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <FieldLabel htmlFor="inv-amount">Requested Amount</FieldLabel>
                  <Input
                    id="inv-amount"
                    type="text"
                    inputMode="decimal"
                    value={amountMajor}
                    onChange={(e) => setAmountMajor(e.target.value)}
                    placeholder="45.00"
                    className="measured"
                  />
                </div>

                <div>
                  <FieldLabel htmlFor="inv-currency" required>
                    Currency
                  </FieldLabel>
                  <Select
                    id="inv-currency"
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value)}
                  >
                    <option value="USD">USD</option>
                    <option value="EUR">EUR</option>
                    <option value="GBP">GBP</option>
                    <option value="CAD">CAD</option>
                  </Select>
                </div>

                <div>
                  <FieldLabel htmlFor="inv-priority" required>
                    Priority
                  </FieldLabel>
                  <Select
                    id="inv-priority"
                    value={priority}
                    onChange={(e) =>
                      setPriority(e.target.value as "low" | "medium" | "high" | "critical")
                    }
                  >
                    <option value="low">low</option>
                    <option value="medium">medium</option>
                    <option value="high">high</option>
                    <option value="critical">critical</option>
                  </Select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <FieldLabel htmlFor="inv-idem">Idempotency Key</FieldLabel>
                  <Input
                    id="inv-idem"
                    type="text"
                    value={idempotencyKey}
                    onChange={(e) => setIdempotencyKey(e.target.value)}
                    className="measured text-xs"
                  />
                </div>

                <div className="flex items-end pb-2">
                  <label className="flex items-center gap-2 text-xs text-ink-2">
                    <input
                      type="checkbox"
                      checked={isSimulation}
                      onChange={(e) => setIsSimulation(e.target.checked)}
                      className="h-4 w-4 rounded border-rule-2 accent-accent"
                    />
                    Mark case as simulation run
                  </label>
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-rule pt-4">
                <Button type="button" variant="secondary" onClick={() => router.push("/cases")}>
                  Cancel
                </Button>
                <Button type="submit" loading={submitting}>
                  Run Investigation Workflow
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </AuthenticatedShell>
  );
}
