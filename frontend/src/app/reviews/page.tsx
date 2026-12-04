"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge, RiskBadge, StatusBadge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { DataTable, type DataColumn } from "@/components/ui/data-table";
import { Select } from "@/components/ui/input";
import { MoneyDisplay } from "@/components/ui/money-display";
import { ErrorBanner } from "@/components/ui/states";
import { apiFetch } from "@/lib/api-client";
import { formatDateTime } from "@/lib/format";
import type { ReviewQueueItem, ReviewQueueResponse } from "@/lib/types";

const PAGE_SIZE = 20;

export default function ReviewQueuePage() {
  const router = useRouter();
  const [statusFilter, setStatusFilter] = useState("pending");
  const [riskFilter, setRiskFilter] = useState("");
  const [sortBy, setSortBy] = useState<"priority" | "created_at">("priority");
  const [assignedOnlyMe, setAssignedOnlyMe] = useState(false);
  const [offset, setOffset] = useState(0);

  return (
    <AuthenticatedShell
      title="Human Review Center"
      subtitle="Escalated cases requiring backend-validated operator authorization"
      minRole="reviewer"
    >
      {(user) => {
        const params = new URLSearchParams({
          limit: String(PAGE_SIZE),
          offset: String(offset),
          sort_by: sortBy,
          sort_dir: sortBy === "priority" ? "asc" : "desc",
        });
        if (statusFilter) params.set("status", statusFilter);
        if (riskFilter) params.set("risk_tier", riskFilter);
        if (assignedOnlyMe) params.set("assigned_to", user.id);

        return (
          <ReviewQueueContent
            queryString={params.toString()}
            statusFilter={statusFilter}
            riskFilter={riskFilter}
            sortBy={sortBy}
            assignedOnlyMe={assignedOnlyMe}
            offset={offset}
            onStatusChange={(v) => {
              setStatusFilter(v);
              setOffset(0);
            }}
            onRiskChange={(v) => {
              setRiskFilter(v);
              setOffset(0);
            }}
            onSortChange={(v) => {
              setSortBy(v);
              setOffset(0);
            }}
            onAssignedChange={(v) => {
              setAssignedOnlyMe(v);
              setOffset(0);
            }}
            onOffsetChange={setOffset}
            onSelectRow={(row) => router.push(`/reviews/${row.review_id}`)}
          />
        );
      }}
    </AuthenticatedShell>
  );
}

function ReviewQueueContent({
  queryString,
  statusFilter,
  riskFilter,
  sortBy,
  assignedOnlyMe,
  offset,
  onStatusChange,
  onRiskChange,
  onSortChange,
  onAssignedChange,
  onOffsetChange,
  onSelectRow,
}: {
  queryString: string;
  statusFilter: string;
  riskFilter: string;
  sortBy: "priority" | "created_at";
  assignedOnlyMe: boolean;
  offset: number;
  onStatusChange: (v: string) => void;
  onRiskChange: (v: string) => void;
  onSortChange: (v: "priority" | "created_at") => void;
  onAssignedChange: (v: boolean) => void;
  onOffsetChange: (v: number) => void;
  onSelectRow: (row: ReviewQueueItem) => void;
}) {
  const queueQuery = useQuery<ReviewQueueResponse>({
    queryKey: ["reviews", "queue", queryString],
    queryFn: () => apiFetch<ReviewQueueResponse>(`/api/backend/reviews?${queryString}`),
  });

  const columns: DataColumn<ReviewQueueItem>[] = [
    {
      key: "case_number",
      header: "Case #",
      render: (row) => (
        <div>
          <div className="font-mono text-xs font-semibold text-[#1D4ED8]">{row.case_number}</div>
          <div className="text-[11px] text-[#64748B]">v{row.version}</div>
        </div>
      ),
    },
    {
      key: "review_status",
      header: "Review Status",
      render: (row) => <StatusBadge status={row.review_status} />,
    },
    {
      key: "risk",
      header: "Risk",
      render: (row) => <RiskBadge tier={row.risk_tier} score={row.risk_score} />,
    },
    {
      key: "priority",
      header: "Priority",
      render: (row) => (
        <Badge tone={row.priority === "critical" || row.priority === "high" ? "warning" : "neutral"}>
          {row.priority}
        </Badge>
      ),
    },
    {
      key: "amount",
      header: "Requested",
      align: "right",
      render: (row) => (
        <MoneyDisplay amountCents={row.requested_amount_cents} currency={row.currency} showCode />
      ),
    },
    {
      key: "escalation_reason",
      header: "Escalation Reason",
      render: (row) => (
        <span className="line-clamp-2 max-w-xs text-xs text-[#334155]">{row.escalation_reason}</span>
      ),
    },
    {
      key: "created_at",
      header: "Queued",
      render: (row) => (
        <span className="text-xs text-[#64748B] tabular-nums">
          {formatDateTime(row.created_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <Card>
        <CardContent className="p-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <Select
              value={statusFilter}
              onChange={(e) => onStatusChange(e.target.value)}
              aria-label="Filter by review status"
            >
              <option value="">All Review Statuses</option>
              <option value="pending">pending</option>
              <option value="in_review">in_review</option>
              <option value="more_info_requested">more_info_requested</option>
              <option value="escalated">escalated</option>
              <option value="approved">approved</option>
              <option value="approved_modified">approved_modified</option>
              <option value="rejected">rejected</option>
            </Select>

            <Select
              value={riskFilter}
              onChange={(e) => onRiskChange(e.target.value)}
              aria-label="Filter by risk tier"
            >
              <option value="">All Risk Tiers</option>
              <option value="critical">critical</option>
              <option value="high">high</option>
              <option value="medium">medium</option>
              <option value="low">low</option>
            </Select>

            <Select
              value={sortBy}
              onChange={(e) => onSortChange(e.target.value as "priority" | "created_at")}
              aria-label="Sort reviews"
            >
              <option value="priority">Sort: Priority (Highest First)</option>
              <option value="created_at">Sort: Most Recent</option>
            </Select>

            <label className="flex items-center gap-2 rounded-md border border-[#CBD5E1] bg-white px-3 text-xs text-[#334155]">
              <input
                type="checkbox"
                checked={assignedOnlyMe}
                onChange={(e) => onAssignedChange(e.target.checked)}
                className="h-4 w-4 rounded border-[#CBD5E1]"
              />
              Assigned to me only
            </label>
          </div>
        </CardContent>
      </Card>

      {queueQuery.error && (
        <ErrorBanner
          title="Unable to load review queue"
          message={queueQuery.error instanceof Error ? queueQuery.error.message : "Query failed"}
        />
      )}

      <DataTable
        columns={columns}
        rows={queueQuery.data?.items ?? []}
        rowKey={(row) => row.review_id}
        loading={queueQuery.isLoading}
        total={queueQuery.data?.total}
        limit={PAGE_SIZE}
        offset={offset}
        onPageChange={onOffsetChange}
        onRowClick={onSelectRow}
        emptyTitle="No reviews match the current filter"
        emptyDescription="Escalated refund investigations will appear here for human authorization."
      />
    </div>
  );
}
