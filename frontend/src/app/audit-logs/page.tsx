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
      render: (row) => <span className="measured text-xs text-cool">#{row.seq_id}</span>,
    },
    {
      key: "action",
      header: "Action",
      render: (row) => <span className="measured text-xs font-medium text-ink">{row.action}</span>,
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <div className="text-xs">
          <Badge tone="warning">{row.actor_role || row.actor_type}</Badge>
          <div className="measured mt-0.5 max-w-40 truncate text-xs text-muted">
            {row.actor_id}
          </div>
        </div>
      ),
    },
    {
      key: "resource",
      header: "Resource",
      render: (row) => (
        <div className="measured text-xs text-ink-2">
          {row.resource_type}: {row.resource_id.slice(0, 12)}
        </div>
      ),
    },
    {
      key: "hash",
      header: "Entry Hash",
      render: (row) => (
        <span className="measured text-xs text-cool">
          {row.entry_hash.slice(0, 16)}…
        </span>
      ),
    },
    {
      key: "created_at",
      header: "Timestamp",
      render: (row) => (
        <span className="measured text-xs text-muted">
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
      <div className="space-y-4">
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
              className="measured"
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
              <div className="grid grid-cols-2 gap-2 rounded border border-rule bg-paper-3 p-3">
                <div>
                  <span className="text-muted">Event ID:</span>{" "}
                  <span className="measured text-ink">{selectedEntry.event_id}</span>
                </div>
                <div>
                  <span className="text-muted">Timestamp:</span>{" "}
                  <span className="measured text-ink">
                    {formatDateTime(selectedEntry.created_at)}
                  </span>
                </div>
                <div>
                  <span className="text-muted">Actor:</span>{" "}
                  <span className="text-ink">
                    {selectedEntry.actor_type} ({selectedEntry.actor_role || "system"})
                  </span>
                </div>
                <div>
                  <span className="text-muted">Case ID:</span>{" "}
                  <span className="measured text-ink">{selectedEntry.case_id || "None"}</span>
                </div>
              </div>

              <div>
                <div className="mb-1 font-medium text-muted">Redacted Metadata</div>
                <pre className="measured max-h-44 overflow-auto rounded border border-rule bg-paper-3 p-3 text-xs text-ink">
                  {JSON.stringify(selectedEntry.details, null, 2)}
                </pre>
              </div>

              <div className="space-y-1.5 rounded border border-rule bg-paper-3 p-3 text-xs">
                <div className="truncate">
                  <span className="text-muted">Previous Hash: </span>
                  <span className="measured text-cool">{selectedEntry.prev_hash}</span>
                </div>
                <div className="truncate">
                  <span className="text-muted">Entry Hash: </span>
                  <span className="measured text-cool">{selectedEntry.entry_hash}</span>
                </div>
              </div>
            </div>
          )}
        </Modal>
      </div>
    </AuthenticatedShell>
  );
}
