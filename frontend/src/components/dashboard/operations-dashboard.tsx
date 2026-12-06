"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, CheckCircle2, ClipboardCheck, Clock, ShieldAlert } from "lucide-react";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { QuickAiLauncher } from "@/components/dashboard/quick-ai-launcher";
import { Badge, RiskBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { KpiCard } from "@/components/ui/kpi-card";
import { MoneyDisplay } from "@/components/ui/money-display";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import { apiFetch } from "@/lib/api-client";
import { formatDuration, roleAtLeast } from "@/lib/format";
import type {
  InvestigationAnalyticsResponse,
  OverviewAnalyticsResponse,
  RefundAnalyticsResponse,
  ReviewAnalyticsResponse,
  RiskAnalyticsResponse,
  UserProfile,
} from "@/lib/types";

export function OperationsDashboard({ user }: { user: UserProfile }) {
  const overviewQuery = useQuery<OverviewAnalyticsResponse>({
    queryKey: ["analytics", "overview"],
    queryFn: () => apiFetch<OverviewAnalyticsResponse>("/api/backend/analytics/overview"),
  });

  const refundsQuery = useQuery<RefundAnalyticsResponse>({
    queryKey: ["analytics", "refunds"],
    queryFn: () => apiFetch<RefundAnalyticsResponse>("/api/backend/analytics/refunds"),
  });

  const riskQuery = useQuery<RiskAnalyticsResponse>({
    queryKey: ["analytics", "risk-distribution"],
    queryFn: () => apiFetch<RiskAnalyticsResponse>("/api/backend/analytics/risk-distribution"),
  });

  const investigationsQuery = useQuery<InvestigationAnalyticsResponse>({
    queryKey: ["analytics", "investigations"],
    queryFn: () => apiFetch<InvestigationAnalyticsResponse>("/api/backend/analytics/investigations"),
  });

  const reviewsQuery = useQuery<ReviewAnalyticsResponse>({
    queryKey: ["analytics", "reviews"],
    queryFn: () => apiFetch<ReviewAnalyticsResponse>("/api/backend/analytics/reviews"),
  });

  if (overviewQuery.isLoading) {
    return <LoadingSkeleton rows={8} />;
  }

  if (overviewQuery.error) {
    return (
      <ErrorBanner
        title="Unable to load operations analytics"
        message={overviewQuery.error instanceof Error ? overviewQuery.error.message : "Query error"}
      />
    );
  }

  const ov = overviewQuery.data;
  if (!ov) return null;

  const riskChartData = riskQuery.data
    ? [
        { tier: "Low", count: riskQuery.data.low_count },
        { tier: "Medium", count: riskQuery.data.medium_count },
        { tier: "High", count: riskQuery.data.high_count },
        { tier: "Critical", count: riskQuery.data.critical_count },
      ]
    : [];

  const workflowChartData = investigationsQuery.data
    ? Object.entries(investigationsQuery.data.status_distribution).map(([status, count]) => ({
        status,
        count,
      }))
    : [];

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <QuickAiLauncher />

      {/* KPI Strip */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Total Refund Cases"
          value={ov.total_cases}
          subtext={`${ov.approved_cases} approved · ${ov.rejected_cases} rejected`}
          icon={<Activity className="h-4 w-4" />}
        />
        <KpiCard
          label="Pending Human Reviews"
          value={ov.pending_human_reviews}
          subtext={`${ov.human_reviewed_count} completed reviews`}
          icon={<ClipboardCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Authorization Split"
          value={`${ov.auto_authorized_count} Auto`}
          subtext={`${ov.human_reviewed_count} human-reviewed decisions`}
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Avg Investigation Latency"
          value={formatDuration(ov.avg_investigation_duration_seconds)}
          subtext={`${ov.completed_investigations} completed · ${ov.failed_investigations} failed`}
          icon={<Clock className="h-4 w-4" />}
        />
      </div>

      {/* Simulated Refund Volume by Currency (never mixed into one total) */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Simulated Refund Volume by Currency</CardTitle>
            <CardDescription>
              Totals are grouped strictly per ISO currency code using integer minor-unit ledger records.
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Link href="/cases">
              <Button variant="secondary" size="sm">
                View Case Directory
              </Button>
            </Link>
            {roleAtLeast(user.role, "reviewer") && (
              <Link href="/reviews">
                <Button size="sm">Open Review Queue</Button>
              </Link>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {ov.simulated_refund_totals_by_currency.length === 0 ? (
            <EmptyState
              title="No simulated refunds executed yet"
              description="Submit a refund investigation to see per-currency simulated ledger totals."
            />
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {ov.simulated_refund_totals_by_currency.map((item) => (
                <div
                  key={item.currency}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-[#475569]">
                      {item.currency}
                    </span>
                    <span className="text-xs text-[#64748B] tabular-nums">
                      {item.transaction_count} tx
                    </span>
                  </div>
                  <div className="mt-1.5 text-lg font-semibold">
                    <MoneyDisplay amountCents={item.total_amount_cents} currency={item.currency} />
                  </div>
                </div>
              ))}
            </div>
          )}

          {refundsQuery.data && (
            <div className="mt-4 flex flex-wrap gap-4 border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B] tabular-nums">
              <span>
                Successful simulated refunds:{" "}
                <strong className="text-[#065F46]">{refundsQuery.data.successful_refunds}</strong>
              </span>
              <span>
                Failed refund attempts:{" "}
                <strong className="text-[#991B1B]">
                  {refundsQuery.data.failed_refund_attempts}
                </strong>
              </span>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Charts Row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Deterministic Risk Distribution</CardTitle>
              <CardDescription>
                Assessments scored 0–100 by Python fraud & policy rules.
              </CardDescription>
            </div>
            <ShieldAlert className="h-4 w-4 text-[#64748B]" />
          </CardHeader>
          <CardContent>
            {riskChartData.every((d) => d.count === 0) ? (
              <EmptyState
                title="No risk assessments recorded"
                description="Risk distribution appears once investigations run."
              />
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={riskChartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                    <XAxis dataKey="tier" tick={{ fontSize: 12, fill: "#475569" }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748B" }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        borderColor: "#E2E8F0",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" fill="#1D4ED8" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {riskQuery.data && riskQuery.data.human_review_rate_by_risk.length > 0 && (
              <div className="mt-4 space-y-2 border-t border-[#E2E8F0] pt-3">
                <div className="text-xs font-medium text-[#475569]">
                  Human Review Escalation Rate by Risk Tier
                </div>
                <div className="flex flex-wrap gap-2">
                  {riskQuery.data.human_review_rate_by_risk.map((row) => (
                    <div
                      key={row.risk_tier}
                      className="flex items-center gap-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-xs"
                    >
                      <RiskBadge tier={row.risk_tier} />
                      <span className="tabular-nums text-[#475569]">
                        {Math.round(row.human_review_rate * 100)}% ({row.escalated_cases}/
                        {row.total_cases})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>LangGraph Workflow Run Outcomes</CardTitle>
              <CardDescription>
                Completed, interrupted (HITL), and failed execution counts.
              </CardDescription>
            </div>
            {investigationsQuery.data && (
              <Badge tone="neutral" className="tabular-nums">
                Success Rate: {Math.round(investigationsQuery.data.success_rate * 100)}%
              </Badge>
            )}
          </CardHeader>
          <CardContent>
            {workflowChartData.length === 0 ? (
              <EmptyState
                title="No workflow runs recorded"
                description="Execution telemetry appears after starting an investigation."
              />
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={workflowChartData}
                    margin={{ top: 8, right: 12, left: -12, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                    <XAxis dataKey="status" tick={{ fontSize: 12, fill: "#475569" }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748B" }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        borderColor: "#E2E8F0",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" fill="#0F172A" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {reviewsQuery.data && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B] tabular-nums">
                <span>
                  Approved: <strong className="text-[#0F172A]">{reviewsQuery.data.approved_count}</strong>{" "}
                  · Rejected:{" "}
                  <strong className="text-[#0F172A]">{reviewsQuery.data.rejected_count}</strong> ·
                  Escalated:{" "}
                  <strong className="text-[#0F172A]">{reviewsQuery.data.escalated_count}</strong>
                </span>
                <span>
                  Avg Review Time:{" "}
                  <strong className="text-[#0F172A]">
                    {formatDuration(reviewsQuery.data.avg_review_duration_seconds)}
                  </strong>
                </span>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
