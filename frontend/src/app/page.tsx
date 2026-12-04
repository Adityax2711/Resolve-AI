"use client";

import { OperationsDashboard } from "@/components/dashboard/operations-dashboard";
import { AuthenticatedShell } from "@/components/layout/authenticated-shell";

export default function HomePage() {
  return (
    <AuthenticatedShell
      title="Operations Overview"
      subtitle="Live refund resolution metrics, risk distribution, and workflow telemetry"
    >
      {(user) => <OperationsDashboard user={user} />}
    </AuthenticatedShell>
  );
}
