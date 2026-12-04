import { CheckCircle2, ShieldCheck, Sparkles, XCircle } from "lucide-react";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { MoneyDisplay } from "@/components/ui/money-display";

export function AdvisoryVsGateComparison({
  aiRecommendation,
  gateDecision,
  currency,
}: {
  aiRecommendation: Record<string, unknown> | null;
  gateDecision: Record<string, unknown> | null;
  currency: string;
}) {
  const recAction = aiRecommendation?.action ? String(aiRecommendation.action) : "Pending";
  const recReasoning = aiRecommendation?.reasoning
    ? String(aiRecommendation.reasoning)
    : "No advisory recommendation recorded yet.";
  const recMode = aiRecommendation?.provider_mode
    ? String(aiRecommendation.provider_mode)
    : "unknown";
  const recEvidence = Array.isArray(aiRecommendation?.supporting_evidence)
    ? (aiRecommendation.supporting_evidence as string[])
    : [];

  const gateDecisionStr = gateDecision?.decision ? String(gateDecision.decision) : "Pending";
  const gateAuthorized = gateDecision?.authorized_for_auto_refund === true;
  const gateAmount =
    typeof gateDecision?.approved_amount_cents === "number"
      ? gateDecision.approved_amount_cents
      : null;
  const gateCurrency = gateDecision?.currency ? String(gateDecision.currency) : currency;
  const gateReasons = Array.isArray(gateDecision?.reasons)
    ? (gateDecision.reasons as string[])
    : [];
  const ruleChecks =
    gateDecision?.rule_checks && typeof gateDecision.rule_checks === "object"
      ? (gateDecision.rule_checks as Record<string, boolean>)
      : {};

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {/* Advisory AI Panel */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#64748B]" />
            <div>
              <CardTitle>AI Advisory Recommendation</CardTitle>
              <CardDescription>Advisory only — never authorizes financial funds</CardDescription>
            </div>
          </div>
          <Badge tone="neutral">{recMode}</Badge>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2">
            <span className="text-xs font-medium text-[#64748B]">Suggested Action</span>
            <Badge tone="info">{recAction}</Badge>
          </div>
          <p className="text-xs leading-5 text-[#334155]">{recReasoning}</p>
          {recEvidence.length > 0 && (
            <div>
              <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Cited Evidence
              </div>
              <div className="flex flex-wrap gap-1.5">
                {recEvidence.map((item, idx) => (
                  <span
                    key={`${item}-${idx}`}
                    className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 font-mono text-[11px] text-[#475569]"
                  >
                    {item}
                  </span>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Deterministic Authorization Authority */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[#1D4ED8]" />
            <div>
              <CardTitle>Deterministic Decision Gate</CardTitle>
              <CardDescription>Sole authority for automated refund execution</CardDescription>
            </div>
          </div>
          <StatusBadge status={gateDecisionStr} />
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2">
              <div className="text-[11px] text-[#64748B]">Auto-Execute</div>
              <div className="mt-0.5 text-xs font-semibold text-[#0F172A]">
                {gateAuthorized ? "PERMITTED" : "DENIED / ESCALATED"}
              </div>
            </div>
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2">
              <div className="text-[11px] text-[#64748B]">Authorized Amount</div>
              <div className="mt-0.5 text-xs font-semibold">
                <MoneyDisplay amountCents={gateAmount} currency={gateCurrency} showCode />
              </div>
            </div>
          </div>

          {gateReasons.length > 0 && (
            <ul className="space-y-1 text-xs text-[#334155]">
              {gateReasons.map((reason, idx) => (
                <li key={idx}>• {reason}</li>
              ))}
            </ul>
          )}

          {Object.keys(ruleChecks).length > 0 && (
            <div className="border-t border-[#E2E8F0] pt-2.5">
              <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                Rule Checks
              </div>
              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                {Object.entries(ruleChecks).map(([rule, passed]) => (
                  <div key={rule} className="flex items-center gap-1.5 text-[#475569]">
                    {passed ? (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[#059669]" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 shrink-0 text-[#DC2626]" />
                    )}
                    <span className="truncate font-mono">{rule}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
