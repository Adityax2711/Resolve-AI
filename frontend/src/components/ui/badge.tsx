import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "info" | "success" | "warning" | "critical";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-paper-3 text-ink-2 border-rule-2",
  info: "bg-cool-soft text-cool border-rule-2",
  success: "bg-ok-soft text-ok border-rule-2",
  warning: "bg-accent-soft text-accent border-rule-2",
  critical: "bg-bad-soft text-bad border-rule-2",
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
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-medium leading-4 ${TONE_CLASSES[tone]} ${className}`}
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
  const label = t.charAt(0).toUpperCase() + t.slice(1);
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
      <span>{label}</span>
      {score !== null && score !== undefined && <span className="measured">{score}/100</span>}
    </Badge>
  );
}
