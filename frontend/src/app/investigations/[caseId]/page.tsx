"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense } from "react";
import { AdvisoryVsGateComparison } from "@/components/investigations/advisory-vs-gate";
import { WorkflowTimeline } from "@/components/investigations/workflow-timeline";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge, RiskBadge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MoneyDisplay } from "@/components/ui/money-display";
import { ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import { ApiError, apiFetch } from "@/lib/api-client";
import { formatDateTime, roleAtLeast } from "@/lib/format";
import type {
  AgentRunResponse,
  InvestigateRefundResponse,
  InvestigationDetailResponse,
  WorkflowStatusResponse,
} from "@/lib/types";

function InvestigationDetailContent() {
  const params = useParams<{ caseId: string }>();
  const caseId = params.caseId;
  const queryClient = useQueryClient();

  const detailQuery = useQuery<InvestigationDetailResponse>({
    queryKey: ["investigation", caseId],
    queryFn: () =>
      apiFetch<InvestigationDetailResponse>(`/api/backend/refunds/${caseId}/investigation`),
  });

  const statusQuery = useQuery<WorkflowStatusResponse>({
    queryKey: ["case-status", caseId],
    queryFn: () => apiFetch<WorkflowStatusResponse>(`/api/backend/refunds/${caseId}/status`),
  });

  const runId = statusQuery.data?.latest_run_id;
  const runQuery = useQuery<AgentRunResponse>({
    queryKey: ["agent-run", runId],
    queryFn: () => apiFetch<AgentRunResponse>(`/api/backend/agent/runs/${runId}`),
    enabled: Boolean(runId),
  });

  const retryMutation = useMutation({
    mutationFn: () =>
      apiFetch<InvestigateRefundResponse>(`/api/backend/refunds/${caseId}/retry`, {
        method: "POST",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["investigation", caseId] });
      void queryClient.invalidateQueries({ queryKey: ["case-status", caseId] });
      void queryClient.invalidateQueries({ queryKey: ["agent-run"] });
    },
  });

  return (
    <AuthenticatedShell
      title={detailQuery.data ? `Case ${detailQuery.data.case.case_number}` : "Investigation Workspace"}
      subtitle={detailQuery.data ? `Case ID: ${detailQuery.data.case.id}` : "Loading investigation..."}
    >
      {(user) => {
        if (detailQuery.isLoading) {
          return <LoadingSkeleton rows={8} />;
        }
        if (detailQuery.error || !detailQuery.data) {
          return (
            <ErrorBanner
              title="Unable to load investigation"
              message={
                detailQuery.error instanceof ApiError
                  ? detailQuery.error.detail
                  : "Case could not be loaded."
              }
            />
          );
        }

        const detail = detailQuery.data;
        const c = detail.case;
        const latestRisk = detail.risk_assessments[detail.risk_assessments.length - 1] ?? null;
        const latestReview = detail.human_reviews[detail.human_reviews.length - 1] ?? null;

        return (
          <div className="mx-auto max-w-7xl space-y-6">
            {/* Top Summary Bar */}
            <Card>
              <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4">
                <div className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={c.status} />
                  {latestRisk && (
                    <RiskBadge tier={latestRisk.risk_tier} score={latestRisk.risk_score} />
                  )}
                  <Badge tone="neutral">{c.category || "unclassified"}</Badge>
                  <span className="text-xs text-[#64748B]">
                    Order: <strong className="font-mono text-[#0F172A]">{c.submitted_order_ref || "—"}</strong>
                  </span>
                  <span className="text-xs text-[#64748B]">
                    Requested:{" "}
                    <MoneyDisplay
                      amountCents={c.requested_amount_cents}
                      currency={c.currency}
                      showCode
                    />
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {latestReview && roleAtLeast(user.role, "reviewer") && (
                    <Link href={`/reviews/${latestReview.id}`}>
                      <Button size="sm" variant="secondary">
                        Open Human Review
                      </Button>
                    </Link>
                  )}
                  {c.status === "FAILED_ESCALATED" && (
                    <Button
                      size="sm"
                      loading={retryMutation.isPending}
                      onClick={() => retryMutation.mutate()}
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      Retry Workflow
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>

            {retryMutation.error && (
              <ErrorBanner
                title="Retry failed"
                message={
                  retryMutation.error instanceof ApiError
                    ? retryMutation.error.detail
                    : "Unable to retry workflow."
                }
              />
            )}

            <WorkflowTimeline
              caseId={caseId}
              nodeTrace={runQuery.data?.node_trace ?? []}
              workflowStatus={statusQuery.data?.workflow_status ?? "pending"}
            />

            <AdvisoryVsGateComparison
              aiRecommendation={detail.ai_recommendation}
              gateDecision={latestRisk?.gate_decision ?? null}
              currency={c.currency}
            />

            {/* Evidence, Risk Factors, Transactions & Messages */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Complaint &amp; Risk Factors</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-xs">
                  <div>
                    <div className="font-semibold text-[#475569]">Customer Complaint</div>
                    <p className="mt-1 rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[#0F172A]">
                      {c.reason_text}
                    </p>
                  </div>
                  <div>
                    <div className="font-semibold text-[#475569]">Deterministic Risk Factors</div>
                    {latestRisk && latestRisk.risk_factors.length > 0 ? (
                      <ul className="mt-1.5 space-y-1.5">
                        {latestRisk.risk_factors.map((f, idx) => (
                          <li
                            key={idx}
                            className="flex items-center justify-between rounded border border-[#E2E8F0] px-3 py-2"
                          >
                            <div>
                              <span className="font-mono font-semibold text-[#0F172A]">
                                {f.code}
                              </span>
                              <span className="ml-2 text-[#475569]">{f.description}</span>
                            </div>
                            <Badge tone="warning" className="tabular-nums">
                              +{f.points ?? 0}
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-[#64748B]">No adverse deterministic risk factors.</p>
                    )}
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Simulated Ledger &amp; Notifications</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-xs">
                  <div>
                    <div className="font-semibold text-[#475569]">Simulated Refund Transactions</div>
                    {detail.transactions.length === 0 ? (
                      <p className="mt-1 text-[#64748B]">No simulated refund transactions recorded.</p>
                    ) : (
                      <div className="mt-1.5 space-y-2">
                        {detail.transactions.map((tx) => (
                          <div
                            key={tx.id}
                            className="flex items-center justify-between rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2"
                          >
                            <div>
                              <div className="font-mono font-semibold text-[#0F172A]">
                                <MoneyDisplay
                                  amountCents={tx.amount_cents}
                                  currency={tx.currency}
                                  showCode
                                />
                              </div>
                              <div className="text-[11px] text-[#64748B]">
                                Source: {tx.authorization_source} · {formatDateTime(tx.created_at)}
                              </div>
                            </div>
                            <StatusBadge status={tx.status} />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <div className="font-semibold text-[#475569]">Customer Messages</div>
                    {detail.messages.length === 0 ? (
                      <p className="mt-1 text-[#64748B]">No customer notifications sent yet.</p>
                    ) : (
                      <div className="mt-1.5 space-y-2">
                        {detail.messages.map((m) => (
                          <div
                            key={m.id}
                            className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-semibold text-[#0F172A]">{m.subject}</span>
                              <StatusBadge status={m.delivery_status} />
                            </div>
                            <div className="mt-0.5 text-[11px] text-[#64748B]">
                              Template: {m.template_name} · {formatDateTime(m.sent_at)}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>
            </div>
          </div>
        );
      }}
    </AuthenticatedShell>
  );
}

export default function InvestigationDetailPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#F8FAFC]" />}>
      <InvestigationDetailContent />
    </Suspense>
  );
}
