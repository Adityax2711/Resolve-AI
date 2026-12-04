"""Controlled deterministic fraud and risk check tool."""

from app.schemas.tools import RunFraudCheckInput, RunFraudCheckOutput
from app.services.risk_service import build_risk_input_from_records, evaluate_risk


async def run_fraud_check(params: RunFraudCheckInput) -> RunFraudCheckOutput:
    """Run deterministic fraud indicators without fabricating findings."""
    risk_input = build_risk_input_from_records(
        order=params.order,
        customer=params.customer,
        prior_cases=params.prior_cases,
        requested_amount_cents=params.requested_amount_cents,
        requested_currency=params.requested_currency,
        category=params.category,
    )
    assessment = evaluate_risk(risk_input)
    return RunFraudCheckOutput(assessment=assessment)
