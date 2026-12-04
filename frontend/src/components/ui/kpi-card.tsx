import type { ReactNode } from "react";
import { Card, CardContent } from "@/components/ui/card";

export function KpiCard({
  label,
  value,
  subtext,
  icon,
}: {
  label: string;
  value: ReactNode;
  subtext?: string;
  icon?: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-[#64748B]">{label}</span>
          {icon && <span className="text-[#94A3B8]">{icon}</span>}
        </div>
        <div className="mt-2 text-2xl font-semibold tracking-tight text-[#0F172A] tabular-nums">
          {value}
        </div>
        {subtext && <div className="mt-1 text-xs text-[#64748B] tabular-nums">{subtext}</div>}
      </CardContent>
    </Card>
  );
}
