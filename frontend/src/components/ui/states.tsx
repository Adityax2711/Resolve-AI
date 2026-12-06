import { AlertCircle, Inbox } from "lucide-react";
import type { ReactNode } from "react";

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[10px] border border-dashed border-rule-2 bg-paper-3 px-6 py-10 text-center">
      <Inbox className="h-6 w-6 text-muted" strokeWidth={1.5} />
      <h3 className="mt-2.5 text-sm font-medium text-ink">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-muted">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  title = "Request failed",
  message,
}: {
  title?: string;
  message: string;
}) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-md border border-bad bg-bad-soft px-3.5 py-2.5 text-xs text-bad"
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
      <div>
        <div className="font-medium">{title}</div>
        <div className="mt-0.5 text-ink-2">{message}</div>
      </div>
    </div>
  );
}

export function LoadingSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2.5">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-10 w-full rounded-md border border-rule bg-paper-3 motion-safe:animate-pulse motion-reduce:animate-none"
        />
      ))}
    </div>
  );
}
