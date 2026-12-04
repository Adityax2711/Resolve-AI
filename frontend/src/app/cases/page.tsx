"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { DataTable, type DataColumn } from "@/components/ui/data-table";
import { Input, Select } from "@/components/ui/input";
import { MoneyDisplay } from "@/components/ui/money-display";
import { ErrorBanner } from "@/components/ui/states";
import { apiFetch } from "@/lib/api-client";
import { formatDateTime } from "@/lib/format";
import type { RefundCaseListResponse, RefundCaseResponse } from "@/lib/types";

const PAGE_SIZE = 20;

export default function CaseDirectoryPage() {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [offset, setOffset] = useState(0);

  const queryParams = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(offset),
    sort_dir: "desc",
  });
  if (statusFilter) queryParams.set("status", statusFilter);
  if (priorityFilter) queryParams.set("priority", priorityFilter);
  if (categoryFilter) queryParams.set("category", categoryFilter);
  if (search.trim()) queryParams.set("q", search.trim());

  const casesQuery = useQuery<RefundCaseListResponse>({
    queryKey: ["cases", statusFilter, priorityFilter, categoryFilter, search, offset],
    queryFn: () => apiFetch<RefundCaseListResponse>(`/api/backend/refunds?${queryParams.toString()}`),
  });

  const columns: DataColumn<RefundCaseResponse>[] = [
    {
      key: "case_number",
      header: "Case #",
      render: (row) => (
        <div className="font-mono text-xs font-semibold text-[#1D4ED8]">{row.case_number}</div>
      ),
    },
    {
      key: "order",
      header: "Order Ref",
      render: (row) => (
        <span className="font-mono text-xs text-[#475569]">{row.submitted_order_ref || "—"}</span>
      ),
    },
    {
      key: "category",
      header: "Category",
      render: (row) => <span className="text-xs text-[#334155]">{row.category || "—"}</span>,
    },
    {
      key: "requested",
      header: "Requested",
      align: "right",
      render: (row) => (
        <MoneyDisplay amountCents={row.requested_amount_cents} currency={row.currency} showCode />
      ),
    },
    {
      key: "approved",
      header: "Approved",
      align: "right",
      render: (row) => (
        <MoneyDisplay amountCents={row.approved_amount_cents} currency={row.currency} />
      ),
    },
    {
      key: "priority",
      header: "Priority",
      render: (row) => (
        <Badge
          tone={
            row.priority === "critical" || row.priority === "high"
              ? "warning"
              : "neutral"
          }
        >
          {row.priority}
        </Badge>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "created_at",
      header: "Created",
      render: (row) => (
        <span className="text-xs text-[#64748B] tabular-nums">
          {formatDateTime(row.created_at)}
        </span>
      ),
    },
  ];

  return (
    <AuthenticatedShell
      title="Case Directory"
      subtitle="Paginated refund investigation records from PostgreSQL"
    >
      <div className="mx-auto max-w-7xl space-y-4">
        <Card>
          <CardContent className="p-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#94A3B8]" />
                <Input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setOffset(0);
                  }}
                  placeholder="Search case # or order ref..."
                  className="pl-8"
                  aria-label="Search cases"
                />
              </div>

              <Select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setOffset(0);
                }}
                aria-label="Filter by status"
              >
                <option value="">All Statuses</option>
                <option value="AUTO_RESOLVED">AUTO_RESOLVED</option>
                <option value="HUMAN_RESOLVED">HUMAN_RESOLVED</option>
                <option value="PENDING_HUMAN">PENDING_HUMAN</option>
                <option value="MORE_INFO_REQUIRED">MORE_INFO_REQUIRED</option>
                <option value="INVESTIGATING">INVESTIGATING</option>
                <option value="REJECTED">REJECTED</option>
                <option value="FAILED_ESCALATED">FAILED_ESCALATED</option>
              </Select>

              <Select
                value={priorityFilter}
                onChange={(e) => {
                  setPriorityFilter(e.target.value);
                  setOffset(0);
                }}
                aria-label="Filter by priority"
              >
                <option value="">All Priorities</option>
                <option value="critical">critical</option>
                <option value="high">high</option>
                <option value="medium">medium</option>
                <option value="low">low</option>
              </Select>

              <Select
                value={categoryFilter}
                onChange={(e) => {
                  setCategoryFilter(e.target.value);
                  setOffset(0);
                }}
                aria-label="Filter by category"
              >
                <option value="">All Categories</option>
                <option value="damaged">damaged</option>
                <option value="wrong_item">wrong_item</option>
                <option value="missing_item">missing_item</option>
                <option value="late_delivery">late_delivery</option>
                <option value="duplicate_charge">duplicate_charge</option>
                <option value="changed_mind">changed_mind</option>
                <option value="other">other</option>
              </Select>
            </div>
          </CardContent>
        </Card>

        {casesQuery.error && (
          <ErrorBanner
            title="Unable to load case directory"
            message={casesQuery.error instanceof Error ? casesQuery.error.message : "Query error"}
          />
        )}

        <DataTable
          columns={columns}
          rows={casesQuery.data?.items ?? []}
          rowKey={(row) => row.id}
          loading={casesQuery.isLoading}
          total={casesQuery.data?.total}
          limit={PAGE_SIZE}
          offset={offset}
          onPageChange={setOffset}
          onRowClick={(row) => router.push(`/investigations/${row.id}`)}
          emptyTitle="No matching refund cases"
          emptyDescription="Create a new refund investigation or clear your active filters."
        />
      </div>
    </AuthenticatedShell>
  );
}
