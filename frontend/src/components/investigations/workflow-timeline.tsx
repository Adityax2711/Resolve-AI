"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Circle, Radio, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime } from "@/lib/format";

const WORKFLOW_NODES = [
  "classify",
  "gather_evidence",
  "check_policy",
  "assess_risk",
  "recommend",
  "decision_gate",
  "execute_refund",
  "queue_for_human",
  "notify_customer",
] as const;

interface LiveEventEntry {
  id: string;
  event: string;
  timestamp: string;
  summary: string;
}

export function WorkflowTimeline({
  caseId,
  nodeTrace,
  workflowStatus,
}: {
  caseId: string;
  nodeTrace: Array<{ node: string; status: string; timestamp: string }>;
  workflowStatus: string;
}) {
  const queryClient = useQueryClient();
  const [sseState, setSseState] = useState<"connecting" | "live" | "degraded">("connecting");
  const [liveEvents, setLiveEvents] = useState<LiveEventEntry[]>([]);

  useEffect(() => {
    const source = new EventSource(`/api/sse/refunds/${encodeURIComponent(caseId)}`);

    const recordEvent = (eventName: string, rawData: string) => {
      let parsed: Record<string, unknown> = {};
      try {
        parsed = JSON.parse(rawData) as Record<string, unknown>;
      } catch {
        // Ignore malformed payload
      }

      if (eventName === "stream_degraded") {
        setSseState("degraded");
      } else {
        setSseState("live");
      }

      const ts = parsed.timestamp ? String(parsed.timestamp) : new Date().toISOString();
      const summary = JSON.stringify(parsed);

      setLiveEvents((prev) => [
        { id: `${eventName}-${ts}-${prev.length}`, event: eventName, timestamp: ts, summary },
        ...prev.slice(0, 14),
      ]);

      if (eventName !== "heartbeat" && eventName !== "snapshot") {
        void queryClient.invalidateQueries({ queryKey: ["investigation", caseId] });
        void queryClient.invalidateQueries({ queryKey: ["case-status", caseId] });
      }
    };

    const eventNames = [
      "snapshot",
      "investigation_started",
      "classification_completed",
      "evidence_gathered",
      "risk_assessed",
      "human_review_required",
      "refund_executed",
      "investigation_completed",
      "stream_degraded",
    ];

    for (const name of eventNames) {
      source.addEventListener(name, (evt) => {
        recordEvent(name, (evt as MessageEvent).data);
      });
    }

    source.onerror = () => {
      setSseState("degraded");
      // Authoritative state reconciliation via REST on SSE reconnect/error
      void queryClient.invalidateQueries({ queryKey: ["investigation", caseId] });
      void queryClient.invalidateQueries({ queryKey: ["case-status", caseId] });
    };

    return () => {
      source.close();
    };
  }, [caseId, queryClient]);

  const traceMap = new Map(nodeTrace.map((t) => [t.node, t]));

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>9-Node LangGraph Execution &amp; Live SSE Feed</CardTitle>
          <CardDescription>
            Reflects real AgentRun node traces and backend Redis Pub/Sub events (no simulated progress).
          </CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <Badge
            tone={
              sseState === "live" ? "success" : sseState === "degraded" ? "warning" : "neutral"
            }
          >
            <Radio className="h-3 w-3" />
            SSE: {sseState}
          </Badge>
          <Badge tone="neutral">{workflowStatus}</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {WORKFLOW_NODES.map((node) => {
            const entry = traceMap.get(node);
            const failed = entry?.status === "failed" || entry?.status === "blocked";
            const done = Boolean(entry && !failed);
            return (
              <div
                key={node}
                className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
                  failed
                    ? "border-[#FECACA] bg-[#FEF2F2]"
                    : done
                      ? "border-[#A7F3D0] bg-[#ECFDF5]/60"
                      : "border-[#E2E8F0] bg-[#F8FAFC]"
                }`}
              >
                <div className="flex items-center gap-2">
                  {failed ? (
                    <XCircle className="h-3.5 w-3.5 text-[#DC2626]" />
                  ) : done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#059669]" />
                  ) : (
                    <Circle className="h-3.5 w-3.5 text-[#94A3B8]" />
                  )}
                  <span className="font-mono font-medium text-[#0F172A]">{node}</span>
                </div>
                {entry && <span className="text-[10px] text-[#64748B]">{entry.status}</span>}
              </div>
            );
          })}
        </div>

        {sseState === "degraded" && (
          <div className="rounded border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs text-[#92400E]">
            Live SSE stream disconnected or Redis Pub/Sub unavailable. State reconciles automatically
            from PostgreSQL REST endpoints.
          </div>
        )}

        {liveEvents.length > 0 && (
          <div className="border-t border-[#E2E8F0] pt-3">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Recent SSE Events (No Replay; Reconcile via REST)
            </div>
            <div className="max-h-36 space-y-1.5 overflow-y-auto font-mono text-[11px]">
              {liveEvents.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-center justify-between gap-3 rounded bg-[#F8FAFC] px-2.5 py-1 text-[#334155]"
                >
                  <span className="font-semibold text-[#1D4ED8]">{ev.event}</span>
                  <span className="truncate text-[#64748B]">{ev.summary}</span>
                  <span className="shrink-0 text-[10px] text-[#94A3B8]">
                    {formatDateTime(ev.timestamp)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
