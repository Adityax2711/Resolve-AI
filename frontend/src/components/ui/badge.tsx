import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "info" | "success" | "warning" | "critical";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-[#F1F5F9] text-[#475569] border-[#E2E8F0]",
  info: "bg-[#EFF6FF] text-[#1E40AF] border-[#BFDBFE]",
  success: "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]",
  warning: "bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]",
  critical: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
};

export function Badge({
  tone = "neutral",
  className = "",
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium leading-4 ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

const STATUS_TONE_MAP: Record<string, BadgeTone> = {
  AUTO_RESOLVED: "success",
  HUMAN_RESOLVED: "success",
  completed: "success",
  approved: "success",
  approved_modified: "success",
  sent_synthetic: "success",
  ready: "success",
  ok: "success",
  PENDING_HUMAN: "warning",
  MORE_INFO_REQUIRED: "warning",
  pending: "warning",
  more_info_requested: "warning",
  escalated: "warning",
  interrupted: "warning",
  in_review: "info",
  INVESTIGATING: "info",
  running: "info",
  NEW: "neutral",
  REJECTED: "critical",
  FAILED_ESCALATED: "critical",
  rejected: "critical",
  failed: "critical",
  not_ready: "critical",
};

export function StatusBadge({ status }: { status: string | null | undefined }) {
  const value = status || "unknown";
  const tone = STATUS_TONE_MAP[value] ?? "neutral";
  return <Badge tone={tone}>{value}</Badge>;
}

export function RiskBadge({
  tier,
  score,
}: {
  tier: string | null | undefined;
  score?: number | null;
}) {
  const t = (tier || "unknown").toLowerCase();
  const tone: BadgeTone =
    t === "low"
      ? "success"
      : t === "medium"
        ? "warning"
        : t === "high" || t === "critical"
          ? "critical"
          : "neutral";

  return (
    <Badge tone={tone} className="tabular-nums">
      <span>{t.toUpperCase()}</span>
      {score !== null && score !== undefined && <span>· {score}/100</span>}
    </Badge>
  );
}
