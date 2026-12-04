"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowUpRight, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AdvisoryVsGateComparison } from "@/components/investigations/advisory-vs-gate";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge, RiskBadge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldLabel, Input, Select, Textarea } from "@/components/ui/input";
import { MoneyDisplay } from "@/components/ui/money-display";
import { ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import { ApiError, apiFetch } from "@/lib/api-client";
import { formatDateTime, parseMajorToMinorUnits } from "@/lib/format";
import type { ReviewActionResponse, ReviewDetailResponse, UserProfile } from "@/lib/types";

const TERMINAL_REVIEW_STATUSES = new Set(["approved", "approved_modified", "rejected"]);

function ReviewDetailContent() {
  const params = useParams<{ reviewId: string }>();
  const reviewId = params.reviewId;
  const queryClient = useQueryClient();

  const detailQuery = useQuery<ReviewDetailResponse>({
    queryKey: ["reviews", "detail", reviewId],
    queryFn: () => apiFetch<ReviewDetailResponse>(`/api/backend/reviews/${reviewId}`),
  });

  return (
    <AuthenticatedShell
      title={
        detailQuery.data?.case?.case_number
          ? `Review — ${String(detailQuery.data.case.case_number)}`
          : "Human Review Inspection"
      }
      subtitle={`Review ID: ${reviewId}`}
      minRole="reviewer"
    >
      {(user) => {
        if (detailQuery.isLoading) return <LoadingSkeleton rows={8} />;
        if (detailQuery.error || !detailQuery.data) {
          return (
            <ErrorBanner
              title="Unable to load review details"
              message={
                detailQuery.error instanceof ApiError
                  ? detailQuery.error.detail
                  : "Review could not be fetched."
              }
            />
          );
        }

        return (
          <ReviewWorkspace
            detail={detailQuery.data}
            user={user}
            onMutated={() => {
              void queryClient.invalidateQueries({ queryKey: ["reviews"] });
            }}
          />
        );
      }}
    </AuthenticatedShell>
  );
}

function ReviewWorkspace({
  detail,
  user,
  onMutated,
}: {
  detail: ReviewDetailResponse;
  user: UserProfile;
  onMutated: () => void;
}) {
  const caseData = detail.case;
  const orderData = detail.order;
  const currency = String(caseData.currency || orderData?.currency || "USD");
  const defaultCents =
    typeof caseData.requested_amount_cents === "number"
      ? caseData.requested_amount_cents
      : typeof orderData?.remaining_refundable_cents === "number"
        ? orderData.remaining_refundable_cents
        : null;

  const [amountInput, setAmountInput] = useState(
    defaultCents !== null ? (defaultCents / 100).toFixed(2) : ""
  );
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  const [customerPrompt, setCustomerPrompt] = useState("");
  const [escalateRole, setEscalateRole] = useState<"senior_reviewer" | "admin">("senior_reviewer");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const isTerminal = TERMINAL_REVIEW_STATUSES.has(detail.review_status);

  const assignMutation = useMutation({
    mutationFn: () =>
      apiFetch<ReviewActionResponse>(`/api/backend/reviews/${detail.review_id}/assign`, {
        method: "POST",
        body: JSON.stringify({
          assignee_id: user.id,
          reason: reason.trim() || "Claimed for review",
          expected_version: detail.version,
        }),
      }),
    onSuccess: (res) => {
      setActionError(null);
      setActionSuccess(`Review assigned (status: ${res.review_status}, v${res.version}).`);
      onMutated();
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.detail : "Assignment failed."),
  });

  const approveMutation = useMutation({
    mutationFn: async () => {
      const parsedCents = amountInput.trim() ? parseMajorToMinorUnits(amountInput) : null;
      if (amountInput.trim() && parsedCents === null) {
        throw new ApiError(400, "Enter a valid positive amount (e.g. 120.00).");
      }
      if (reason.trim().length < 5) {
        throw new ApiError(400, "Decision reason must be at least 5 characters.");
      }
      return apiFetch<ReviewActionResponse>(`/api/backend/reviews/${detail.review_id}/approve`, {
        method: "POST",
        body: JSON.stringify({
          approved_amount_cents: parsedCents,
          reason: reason.trim(),
          operator_notes: notes.trim(),
          expected_version: detail.version,
        }),
      });
    },
    onSuccess: (res) => {
      setActionError(null);
      setActionSuccess(
        res.idempotent_replay
          ? "Approval already recorded (idempotent replay)."
          : `Approved & resumed workflow (case: ${res.case_status}).`
      );
      onMutated();
    },
    onError: (err) =>
      setActionError(err instanceof ApiError ? err.detail : "Approval rejected by backend gate."),
  });

  const rejectMutation = useMutation({
    mutationFn: async () => {
      if (reason.trim().length < 5) {
        throw new ApiError(400, "Rejection reason must be at least 5 characters.");
      }
      return apiFetch<ReviewActionResponse>(`/api/backend/reviews/${detail.review_id}/reject`, {
        method: "POST",
        body: JSON.stringify({
          reason: reason.trim(),
          operator_notes: notes.trim(),
          expected_version: detail.version,
        }),
      });
    },
    onSuccess: (res) => {
      setActionError(null);
      setActionSuccess(`Rejected & resumed workflow (case: ${res.case_status}).`);
      onMutated();
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.detail : "Rejection failed."),
  });

  const moreInfoMutation = useMutation({
    mutationFn: async () => {
      if (reason.trim().length < 5 || customerPrompt.trim().length < 5) {
        throw new ApiError(
          400,
          "Both reason and customer prompt (minimum 5 characters) are required."
        );
      }
      return apiFetch<ReviewActionResponse>(
        `/api/backend/reviews/${detail.review_id}/request-information`,
        {
          method: "POST",
          body: JSON.stringify({
            reason: reason.trim(),
            customer_prompt: customerPrompt.trim(),
            expected_version: detail.version,
          }),
        }
      );
    },
    onSuccess: (res) => {
      setActionError(null);
      setActionSuccess(`Requested additional info (case: ${res.case_status}).`);
      onMutated();
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.detail : "Request failed."),
  });

  const escalateMutation = useMutation({
    mutationFn: async () => {
      if (reason.trim().length < 5) {
        throw new ApiError(400, "Escalation reason must be at least 5 characters.");
      }
      return apiFetch<ReviewActionResponse>(`/api/backend/reviews/${detail.review_id}/escalate`, {
        method: "POST",
        body: JSON.stringify({
          reason: reason.trim(),
          target_role: escalateRole,
          expected_version: detail.version,
        }),
      });
    },
    onSuccess: (res) => {
      setActionError(null);
      setActionSuccess(`Escalated to ${escalateRole} (v${res.version}).`);
      onMutated();
    },
    onError: (err) => setActionError(err instanceof ApiError ? err.detail : "Escalation failed."),
  });

  const busy =
    assignMutation.isPending ||
    approveMutation.isPending ||
    rejectMutation.isPending ||
    moreInfoMutation.isPending ||
    escalateMutation.isPending;

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      {/* Safety Disclaimer & Status Header */}
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4">
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={detail.review_status} />
            <StatusBadge status={String(caseData.status || "")} />
            {detail.risk_assessment && (
              <RiskBadge
                tier={String(detail.risk_assessment.risk_tier)}
                score={Number(detail.risk_assessment.risk_score)}
              />
            )}
            <Badge tone="neutral" className="tabular-nums">
              Optimistic Version: v{detail.version}
            </Badge>
            {detail.authorization_consumed && <Badge tone="success">Token Consumed</Badge>}
          </div>

          <div className="flex items-center gap-2">
            {!isTerminal && (
              <Button size="sm" variant="secondary" loading={busy} onClick={() => assignMutation.mutate()}>
                Claim / Assign to Me
              </Button>
            )}
            <Link href={`/investigations/${String(caseData.id)}`}>
              <Button size="sm" variant="ghost">
                Case Workspace
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>
        </CardContent>
      </Card>

      <div className="flex items-start gap-2.5 rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-4 py-2.5 text-xs text-[#1E40AF]">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
        <div>
          <strong>Independent Authorization Guardrail:</strong> AI recommendations are advisory only.
          Clicking Approve invokes deterministic backend revalidation (order ledger, remaining
          balance, currency, policy window, and role cap) before any simulated refund executes.
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left 2 Columns: Evidence & Audit */}
        <div className="space-y-6 lg:col-span-2">
          <AdvisoryVsGateComparison
            aiRecommendation={detail.ai_recommendation}
            gateDecision={detail.deterministic_authorization_decision}
            currency={currency}
          />

          <Card>
            <CardHeader>
              <CardTitle>Order, Customer &amp; Policy Evidence</CardTitle>
              <CardDescription>{detail.escalation_reason}</CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-4 text-xs md:grid-cols-2">
              <div className="space-y-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="font-semibold text-[#0F172A]">Order Ledger</div>
                {orderData ? (
                  <>
                    <div>
                      Order #: <span className="font-mono">{String(orderData.order_number)}</span>
                    </div>
                    <div>
                      Status: <StatusBadge status={String(orderData.status)} />
                    </div>
                    <div>
                      Total:{" "}
                      <MoneyDisplay
                        amountCents={Number(orderData.total_amount_cents)}
                        currency={String(orderData.currency)}
                        showCode
                      />
                    </div>
                    <div>
                      Remaining Refundable:{" "}
                      <MoneyDisplay
                        amountCents={Number(orderData.remaining_refundable_cents)}
                        currency={String(orderData.currency)}
                        showCode
                      />
                    </div>
                  </>
                ) : (
                  <div className="text-[#991B1B]">No linked order record found.</div>
                )}
              </div>

              <div className="space-y-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="font-semibold text-[#0F172A]">Customer Profile (Role-Scoped)</div>
                {detail.customer ? (
                  <>
                    <div>
                      Tier: <Badge tone="neutral">{String(detail.customer.tier)}</Badge>
                    </div>
                    <div>
                      Account Age:{" "}
                      <span className="tabular-nums">{String(detail.customer.account_age_days)} days</span>
                    </div>
                    <div>
                      Lifetime Orders:{" "}
                      <span className="tabular-nums">{String(detail.customer.lifetime_orders_count)}</span>
                    </div>
                    {detail.customer.email ? (
                      <div>Email: {String(detail.customer.email)}</div>
                    ) : (
                      <div className="text-[#64748B]">
                        PII masked for standard reviewer role (visible to senior_reviewer/admin).
                      </div>
                    )}
                  </>
                ) : (
                  <div className="text-[#64748B]">No verified customer profile.</div>
                )}
              </div>

              {detail.policy_evidence.length > 0 && (
                <div className="space-y-2 md:col-span-2">
                  <div className="font-semibold text-[#475569]">Matched Policy Passages</div>
                  {detail.policy_evidence.map((p, idx) => (
                    <div key={idx} className="rounded border border-[#E2E8F0] p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-[#0F172A]">{String(p.title)}</span>
                        <span className="font-mono text-[11px] text-[#64748B]">
                          {String(p.slug)} v{String(p.version)}
                        </span>
                      </div>
                      <p className="mt-1 text-[#334155]">{String(p.passage)}</p>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Review Transition &amp; Audit Timeline</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {detail.review_events.length === 0 ? (
                <div className="text-[#64748B]">No review transitions recorded yet.</div>
              ) : (
                detail.review_events.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2"
                  >
                    <div>
                      <span className="font-mono font-semibold text-[#0F172A]">{ev.action}</span>
                      <span className="ml-2 text-[#64748B]">
                        {ev.previous_status} → {ev.new_status}
                      </span>
                      {ev.reason && <div className="mt-0.5 text-[#334155]">Reason: {ev.reason}</div>}
                    </div>
                    <span className="tabular-nums text-[11px] text-[#64748B]">
                      {formatDateTime(ev.created_at)}
                    </span>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right Column: Decision Action Dock */}
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Reviewer Decision</CardTitle>
                <CardDescription>
                  All actions write immutable audit logs and enforce optimistic concurrency (v
                  {detail.version}).
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {actionError && <ErrorBanner title="Action Blocked" message={actionError} />}
              {actionSuccess && (
                <div className="rounded-md border border-[#A7F3D0] bg-[#ECFDF5] px-3 py-2 text-xs text-[#065F46]">
                  {actionSuccess}
                </div>
              )}

              {isTerminal ? (
                <div className="space-y-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs text-[#334155]">
                  <div className="font-semibold text-[#0F172A]">Decision Recorded</div>
                  <div>Status: {detail.review_status}</div>
                  <div>Reason: {detail.decision_reason || "—"}</div>
                  <div>
                    Final Amount:{" "}
                    <MoneyDisplay
                      amountCents={detail.final_approved_amount_cents}
                      currency={currency}
                      showCode
                    />
                  </div>
                </div>
              ) : (
                <>
                  <div>
                    <FieldLabel htmlFor="rev-amount">Approved Refund Amount ({currency})</FieldLabel>
                    <Input
                      id="rev-amount"
                      type="text"
                      inputMode="decimal"
                      value={amountInput}
                      onChange={(e) => setAmountInput(e.target.value)}
                      placeholder="150.00"
                    />
                  </div>

                  <div>
                    <FieldLabel htmlFor="rev-reason" required>
                      Decision / Action Reason
                    </FieldLabel>
                    <Textarea
                      id="rev-reason"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="Provide an auditable justification (min 5 chars)..."
                    />
                  </div>

                  <div>
                    <FieldLabel htmlFor="rev-notes">Internal Operator Notes</FieldLabel>
                    <Input
                      id="rev-notes"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Optional internal context"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      loading={approveMutation.isPending}
                      disabled={busy}
                      onClick={() => approveMutation.mutate()}
                    >
                      Approve
                    </Button>
                    <Button
                      variant="danger"
                      loading={rejectMutation.isPending}
                      disabled={busy}
                      onClick={() => rejectMutation.mutate()}
                    >
                      Reject
                    </Button>
                  </div>

                  <div className="border-t border-[#E2E8F0] pt-3 space-y-2">
                    <FieldLabel htmlFor="rev-prompt">Request Customer Information</FieldLabel>
                    <Input
                      id="rev-prompt"
                      value={customerPrompt}
                      onChange={(e) => setCustomerPrompt(e.target.value)}
                      placeholder="Message sent to customer (min 5 chars)..."
                    />
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      loading={moreInfoMutation.isPending}
                      disabled={busy}
                      onClick={() => moreInfoMutation.mutate()}
                    >
                      Request Information (Keep Paused)
                    </Button>
                  </div>

                  <div className="border-t border-[#E2E8F0] pt-3 space-y-2">
                    <FieldLabel htmlFor="rev-escalate">Escalate Review</FieldLabel>
                    <div className="flex gap-2">
                      <Select
                        id="rev-escalate"
                        value={escalateRole}
                        onChange={(e) =>
                          setEscalateRole(e.target.value as "senior_reviewer" | "admin")
                        }
                      >
                        <option value="senior_reviewer">senior_reviewer</option>
                        <option value="admin">admin</option>
                      </Select>
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={escalateMutation.isPending}
                        disabled={busy}
                        onClick={() => escalateMutation.mutate()}
                      >
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Escalate
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

export default function ReviewDetailPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#F8FAFC]" />}>
      <ReviewDetailContent />
    </Suspense>
  );
}
