import { CheckCircle2, ShieldCheck, Sparkles, XCircle } from "lucide-react";
import { Badge, StatusBadge } from "@/components/ui/badge";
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
    <div className="console-panel-grid grid-cols-1 lg:grid-cols-2">
      {/* Advisory AI Column (Cool Instrument Telemetry) */}
      <section className="flex flex-col bg-paper-2">
        <div className="flex items-center justify-between gap-4 border-b border-rule px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-4 w-4 shrink-0 text-cool" />
            <div>
              <h2 className="text-base font-medium tracking-[-0.02em] text-ink">
                AI Advisory Recommendation
              </h2>
              <p className="text-xs text-muted">
                Advisory only — never authorizes financial funds
              </p>
            </div>
          </div>
          <Badge tone="info">{recMode}</Badge>
        </div>

        <div className="space-y-3 p-5 text-sm">
          <div className="flex items-center justify-between rounded-md border border-rule bg-paper-3 px-3 py-2">
            <span className="text-xs font-medium text-muted">Suggested Action</span>
            <Badge tone="info">{recAction}</Badge>
          </div>
          <p className="text-xs leading-5 text-ink-2">{recReasoning}</p>
          {recEvidence.length > 0 && (
            <div className="border-t border-rule pt-3">
              <div className="mb-1.5 text-xs font-medium text-muted">Cited Evidence</div>
              <div className="flex flex-wrap gap-1.5">
                {recEvidence.map((item, idx) => (
                  <span
                    key={`${item}-${idx}`}
                    className="measured rounded border border-rule bg-paper-3 px-2 py-0.5 text-xs text-ink-2"
                  >
                    {item}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Deterministic Authorization Authority Column (Amber/Status Rules) */}
      <section className="flex flex-col bg-paper-2">
        <div className="flex items-center justify-between gap-4 border-b border-rule px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-4 w-4 shrink-0 text-accent" />
            <div>
              <h2 className="text-base font-medium tracking-[-0.02em] text-ink">
                Deterministic Decision Gate
              </h2>
              <p className="text-xs text-muted">Sole authority for automated refund execution</p>
            </div>
          </div>
          <StatusBadge status={gateDecisionStr} />
        </div>

        <div className="space-y-3 p-5 text-sm">
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-md border border-rule bg-paper-3 px-3 py-2">
              <div className="text-xs text-muted">Auto-Execute</div>
              <div className="measured mt-0.5 text-xs font-medium text-ink">
                {gateAuthorized ? "PERMITTED" : "DENIED / ESCALATED"}
              </div>
            </div>
            <div className="rounded-md border border-rule bg-paper-3 px-3 py-2">
              <div className="text-xs text-muted">Authorized Amount</div>
              <div className="mt-0.5 text-xs font-medium">
                <MoneyDisplay amountCents={gateAmount} currency={gateCurrency} showCode />
              </div>
            </div>
          </div>

          {gateReasons.length > 0 && (
            <ul className="space-y-1 text-xs text-ink-2">
              {gateReasons.map((reason, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-1 h-1 w-1 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                  <span>{reason}</span>
                </li>
              ))}
            </ul>
          )}

          {Object.keys(ruleChecks).length > 0 && (
            <div className="border-t border-rule pt-3">
              <div className="mb-1.5 text-xs font-medium text-muted">Rule Checks</div>
              <div className="grid grid-cols-2 gap-1.5 text-xs">
                {Object.entries(ruleChecks).map(([rule, passed]) => (
                  <div key={rule} className="flex items-center gap-1.5 text-ink-2">
                    {passed ? (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-ok" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 shrink-0 text-bad" />
                    )}
                    <span className="measured truncate">{rule}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
