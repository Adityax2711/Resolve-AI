"use client";

import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { EmptyState, LoadingSkeleton } from "@/components/ui/states";

export interface DataColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  render: (row: T) => ReactNode;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  emptyTitle = "No records found",
  emptyDescription = "Adjust filters or create a new record to view results.",
  total,
  limit,
  offset,
  onPageChange,
  onRowClick,
}: {
  columns: DataColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  total?: number;
  limit?: number;
  offset?: number;
  onPageChange?: (nextOffset: number) => void;
  onRowClick?: (row: T) => void;
}) {
  if (loading) {
    return <LoadingSkeleton rows={6} />;
  }

  if (rows.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  const showPagination =
    typeof total === "number" &&
    typeof limit === "number" &&
    typeof offset === "number" &&
    typeof onPageChange === "function";

  const currentPage = showPagination ? Math.floor(offset / limit) + 1 : 1;
  const totalPages = showPagination ? Math.max(1, Math.ceil(total / limit)) : 1;

  return (
    <div className="overflow-hidden rounded-[10px] border border-rule bg-paper-2">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead className="border-b border-rule bg-paper-3 text-xs font-medium text-muted">
            <tr>
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`whitespace-nowrap px-4 py-3 ${col.align === "right" ? "text-right" : "text-left"}`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {rows.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={
                  onRowClick
                    ? "console-btn cursor-pointer hover:bg-paper-3"
                    : "hover:bg-paper-3"
                }
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`px-4 py-3 align-middle text-ink ${
                      col.align === "right" ? "text-right" : "text-left"
                    }`}
                  >
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showPagination && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule bg-paper-3 px-4 py-2.5 text-xs text-muted">
          <span className="measured">
            Showing {offset + 1} to {Math.min(offset + rows.length, total)} of {total} (Page{" "}
            {currentPage} of {totalPages})
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={offset <= 0}
              onClick={() => onPageChange(Math.max(0, offset - limit))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={offset + limit >= total}
              onClick={() => onPageChange(offset + limit)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
