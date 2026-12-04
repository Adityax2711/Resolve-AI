"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DataTable, type DataColumn } from "@/components/ui/data-table";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ErrorBanner } from "@/components/ui/states";
import { apiFetch } from "@/lib/api-client";
import { formatDateTime } from "@/lib/format";
import type { AuditLogEntryDTO, AuditLogListResponse } from "@/lib/types";

const PAGE_SIZE = 25;

export default function AuditTrailPage() {
  const [actionFilter, setActionFilter] = useState("");
  const [resourceFilter, setResourceFilter] = useState("");
  const [caseFilter, setCaseFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedEntry, setSelectedEntry] = useState<AuditLogEntryDTO | null>(null);

  const params = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(offset),
  });
  if (actionFilter.trim()) params.set("action", actionFilter.trim());
  if (resourceFilter.trim()) params.set("resource_type", resourceFilter.trim());
  if (caseFilter.trim()) params.set("case_id", caseFilter.trim());

  const auditQuery = useQuery<AuditLogListResponse>({
    queryKey: ["audit-logs", actionFilter, resourceFilter, caseFilter, offset],
    queryFn: () => apiFetch<AuditLogListResponse>(`/api/backend/audit-logs?${params.toString()}`),
  });

  const columns: DataColumn<AuditLogEntryDTO>[] = [
    {
      key: "seq_id",
      header: "Seq",
      render: (row) => <span className="font-mono text-xs tabular-nums">#{row.seq_id}</span>,
    },
    {
      key: "action",
      header: "Action",
      render: (row) => <span className="font-mono text-xs font-semibold text-[#0F172A]">{row.action}</span>,
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <div className="text-xs">
          <Badge tone="neutral">{row.actor_role || row.actor_type}</Badge>
          <div className="mt-0.5 truncate max-w-[150px] font-mono text-[11px] text-[#64748B]">
            {row.actor_id}
          </div>
        </div>
      ),
    },
    {
      key: "resource",
      header: "Resource",
      render: (row) => (
        <div className="font-mono text-xs text-[#334155]">
          {row.resource_type}: {row.resource_id.slice(0, 12)}
        </div>
      ),
    },
    {
      key: "hash",
      header: "Entry Hash",
      render: (row) => (
        <span className="font-mono text-[11px] text-[#64748B]">
          {row.entry_hash.slice(0, 16)}…
        </span>
      ),
    },
    {
      key: "created_at",
      header: "Timestamp",
      render: (row) => (
        <span className="text-xs text-[#64748B] tabular-nums">
          {formatDateTime(row.created_at)}
        </span>
      ),
    },
  ];

  return (
    <AuthenticatedShell
      title="Immutable Audit Trail"
      subtitle="Append-only SHA-256 hash-chained audit ledger with server-side PII/secret redaction"
      minRole="senior_reviewer"
    >
      <div className="mx-auto max-w-7xl space-y-4">
        <Card>
          <CardContent className="grid grid-cols-1 gap-3 p-4 md:grid-cols-4">
            <Input
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setOffset(0);
              }}
              placeholder="Filter action (e.g. refund_executed)"
              aria-label="Filter by action"
            />
            <Input
              value={resourceFilter}
              onChange={(e) => {
                setResourceFilter(e.target.value);
                setOffset(0);
              }}
              placeholder="Resource type (e.g. human_review)"
              aria-label="Filter by resource type"
            />
            <Input
              value={caseFilter}
              onChange={(e) => {
                setCaseFilter(e.target.value);
                setOffset(0);
              }}
              placeholder="Case UUID"
              aria-label="Filter by Case UUID"
            />
            <Button
              variant="secondary"
              onClick={() => {
                setActionFilter("");
                setResourceFilter("");
                setCaseFilter("");
                setOffset(0);
              }}
            >
              Clear Filters
            </Button>
          </CardContent>
        </Card>

        {auditQuery.error && (
          <ErrorBanner
            title="Unable to load audit logs"
            message={auditQuery.error instanceof Error ? auditQuery.error.message : "Query failed"}
          />
        )}

        <DataTable
          columns={columns}
          rows={auditQuery.data?.items ?? []}
          rowKey={(row) => row.event_id}
          loading={auditQuery.isLoading}
          total={auditQuery.data?.total}
          limit={PAGE_SIZE}
          offset={offset}
          onPageChange={setOffset}
          onRowClick={(row) => setSelectedEntry(row)}
          emptyTitle="No audit events found"
          emptyDescription="Adjust filters to inspect historical audit records."
        />

        <Modal
          open={Boolean(selectedEntry)}
          onClose={() => setSelectedEntry(null)}
          title={selectedEntry ? `Audit Event #${selectedEntry.seq_id}` : "Audit Event"}
          description={selectedEntry?.action}
        >
          {selectedEntry && (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2 rounded bg-[#F8FAFC] p-3">
                <div>
                  <span className="text-[#64748B]">Event ID:</span>{" "}
                  <span className="font-mono text-[#0F172A]">{selectedEntry.event_id}</span>
                </div>
                <div>
                  <span className="text-[#64748B]">Timestamp:</span>{" "}
                  <span className="tabular-nums text-[#0F172A]">
                    {formatDateTime(selectedEntry.created_at)}
                  </span>
                </div>
                <div>
                  <span className="text-[#64748B]">Actor:</span>{" "}
                  <span className="font-mono text-[#0F172A]">
                    {selectedEntry.actor_type} ({selectedEntry.actor_role || "—"})
                  </span>
                </div>
                <div>
                  <span className="text-[#64748B]">Case ID:</span>{" "}
                  <span className="font-mono text-[#0F172A]">{selectedEntry.case_id || "—"}</span>
                </div>
              </div>

              <div>
                <div className="mb-1 font-semibold text-[#475569]">Redacted Metadata</div>
                <pre className="max-h-44 overflow-auto rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3 font-mono text-[11px] text-[#0F172A]">
                  {JSON.stringify(selectedEntry.details, null, 2)}
                </pre>
              </div>

              <div className="space-y-1 rounded border border-[#E2E8F0] p-3 font-mono text-[11px] text-[#475569]">
                <div className="truncate">prev_hash: {selectedEntry.prev_hash}</div>
                <div className="truncate">entry_hash: {selectedEntry.entry_hash}</div>
              </div>
            </div>
          )}
        </Modal>
      </div>
    </AuthenticatedShell>
  );
}
