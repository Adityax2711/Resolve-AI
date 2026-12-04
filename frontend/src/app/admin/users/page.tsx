"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataColumn } from "@/components/ui/data-table";
import { FieldLabel, Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ErrorBanner } from "@/components/ui/states";
import { ApiError, apiFetch } from "@/lib/api-client";
import { formatDateTime, formatRoleLabel } from "@/lib/format";
import type { UserListResponse, UserProfile, UserRole } from "@/lib/types";

const PAGE_SIZE = 25;

export default function AdminUsersPage() {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [editingUser, setEditingUser] = useState<UserProfile | null>(null);
  const [nextRole, setNextRole] = useState<UserRole>("analyst");
  const [nextActive, setNextActive] = useState(true);
  const [reason, setReason] = useState("");
  const [modalError, setModalError] = useState<string | null>(null);

  const usersQuery = useQuery<UserListResponse>({
    queryKey: ["admin", "users", offset],
    queryFn: () =>
      apiFetch<UserListResponse>(`/api/backend/admin/users?limit=${PAGE_SIZE}&offset=${offset}`),
  });

  const roleMutation = useMutation({
    mutationFn: async () => {
      if (!editingUser) return;
      if (reason.trim().length < 3) {
        throw new ApiError(400, "Audit reason must be at least 3 characters.");
      }
      if (nextRole !== editingUser.role) {
        await apiFetch<UserProfile>(`/api/backend/admin/users/${editingUser.id}/role`, {
          method: "PATCH",
          body: JSON.stringify({ role: nextRole, reason: reason.trim() }),
        });
      }
      if (nextActive !== editingUser.is_active) {
        await apiFetch<UserProfile>(`/api/backend/admin/users/${editingUser.id}/status`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: nextActive, reason: reason.trim() }),
        });
      }
    },
    onSuccess: () => {
      setModalError(null);
      setEditingUser(null);
      setReason("");
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
    onError: (err) => {
      setModalError(err instanceof ApiError ? err.detail : "Failed to update user.");
    },
  });

  return (
    <AuthenticatedShell
      title="User & Role Administration"
      subtitle="Manage operator RBAC roles and active status (all changes are audit logged)"
      minRole="admin"
    >
      {(currentAdmin) => {
        const columns: DataColumn<UserProfile>[] = [
          {
            key: "full_name",
            header: "Operator",
            render: (row) => (
              <div>
                <div className="font-medium text-[#0F172A]">{row.full_name}</div>
                <div className="text-xs text-[#64748B]">{row.email}</div>
              </div>
            ),
          },
          {
            key: "role",
            header: "Role",
            render: (row) => (
              <Badge tone={row.role === "admin" ? "info" : "neutral"}>
                {formatRoleLabel(row.role)}
              </Badge>
            ),
          },
          {
            key: "is_active",
            header: "Status",
            render: (row) => (
              <Badge tone={row.is_active ? "success" : "critical"}>
                {row.is_active ? "Active" : "Inactive"}
              </Badge>
            ),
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
          {
            key: "actions",
            header: "Manage",
            align: "right",
            render: (row) => {
              const isSelf = row.id === currentAdmin.id;
              return (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={isSelf}
                  onClick={() => {
                    setEditingUser(row);
                    setNextRole(row.role);
                    setNextActive(row.is_active);
                    setReason("");
                    setModalError(null);
                  }}
                >
                  {isSelf ? "Current Admin" : "Manage Access"}
                </Button>
              );
            },
          },
        ];

        return (
          <div className="mx-auto max-w-6xl space-y-4">
            {usersQuery.error && (
              <ErrorBanner
                title="Unable to load operator users"
                message={
                  usersQuery.error instanceof Error ? usersQuery.error.message : "Query failed"
                }
              />
            )}

            <DataTable
              columns={columns}
              rows={usersQuery.data?.items ?? []}
              rowKey={(row) => row.id}
              loading={usersQuery.isLoading}
              total={usersQuery.data?.total}
              limit={PAGE_SIZE}
              offset={offset}
              onPageChange={setOffset}
            />

            <Modal
              open={Boolean(editingUser)}
              onClose={() => setEditingUser(null)}
              title={editingUser ? `Manage ${editingUser.full_name}` : "Manage Operator"}
              description={editingUser?.email}
            >
              {editingUser && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    roleMutation.mutate();
                  }}
                  className="space-y-4"
                >
                  {modalError && <ErrorBanner title="Update Rejected" message={modalError} />}

                  <div>
                    <FieldLabel htmlFor="adm-role" required>
                      RBAC Role
                    </FieldLabel>
                    <Select
                      id="adm-role"
                      value={nextRole}
                      onChange={(e) => setNextRole(e.target.value as UserRole)}
                    >
                      <option value="analyst">Analyst</option>
                      <option value="reviewer">Reviewer</option>
                      <option value="senior_reviewer">Senior Reviewer</option>
                      <option value="admin">Admin</option>
                    </Select>
                  </div>

                  <div>
                    <FieldLabel htmlFor="adm-active" required>
                      Account Status
                    </FieldLabel>
                    <Select
                      id="adm-active"
                      value={nextActive ? "active" : "inactive"}
                      onChange={(e) => setNextActive(e.target.value === "active")}
                    >
                      <option value="active">Active</option>
                      <option value="inactive">Inactive (revokes active sessions)</option>
                    </Select>
                  </div>

                  <div>
                    <FieldLabel htmlFor="adm-reason" required>
                      Audit Reason
                    </FieldLabel>
                    <Input
                      id="adm-reason"
                      required
                      minLength={3}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="Role promotion / offboarding ticket reference"
                    />
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => setEditingUser(null)}
                    >
                      Cancel
                    </Button>
                    <Button type="submit" loading={roleMutation.isPending}>
                      Save Changes
                    </Button>
                  </div>
                </form>
              )}
            </Modal>
          </div>
        );
      }}
    </AuthenticatedShell>
  );
}
