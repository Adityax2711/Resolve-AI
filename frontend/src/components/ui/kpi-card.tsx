import type { ReactNode } from "react";

export function KpiCard({
  label,
  value,
  subtext,
}: {
  label: string;
  value: ReactNode;
  subtext?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="bg-paper-2 p-4">
      <div className="whitespace-nowrap text-xs font-medium text-muted">{label}</div>
      <div className="reading mt-2 text-2xl">{value}</div>
      {subtext && <div className="measured mt-2 text-xs text-muted">{subtext}</div>}
    </div>
  );
}
