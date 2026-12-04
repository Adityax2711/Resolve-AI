/** Exact TypeScript interfaces matching ResolveAI Phase 1–3 Pydantic schemas. */

export type UserRole = "analyst" | "reviewer" | "senior_reviewer" | "admin";

export interface HealthResponse {
  status: "ok";
  service: string;
  environment: string;
  llm_provider: string;
  retrieval_mode: string;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: Record<string, string>;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at?: string | null;
}

export interface AuthSessionState {
  authenticated: boolean;
  user: UserProfile | null;
}

export interface RefundCaseResponse {
  id: string;
  case_number: string;
  customer_id: string | null;
  order_id: string | null;
  submitted_order_ref: string | null;
  customer_email: string;
  reason_text: string;
  category: string | null;
  requested_amount_cents: number | null;
  approved_amount_cents: number | null;
  currency: string;
  status: string;
  priority: "low" | "medium" | "high" | "critical";
  langgraph_thread_id: string;
  is_simulation: boolean;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface RefundCaseListResponse {
  items: RefundCaseResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface InvestigateRefundRequest {
  customer_email: string;
  order_ref?: string | null;
  reason_text: string;
  requested_amount_cents?: number | null;
  currency: string;
  priority: "low" | "medium" | "high" | "critical";
  idempotency_key?: string | null;
  is_simulation?: boolean;
}

export interface InvestigateRefundResponse {
  case_id: string;
  case_number: string;
  run_id: string;
  thread_id: string;
  status: string;
  workflow_status: string;
  idempotent_replay: boolean;
}

export interface RiskAssessmentSummary {
  id: string;
  risk_score: number;
  risk_tier: "low" | "medium" | "high" | "critical";
  fraud_score: number;
  risk_factors: Array<{
    code?: string;
    description?: string;
    points?: number;
    severity?: string;
  }>;
  gate_decision: Record<string, unknown>;
  created_at: string;
}

export interface HumanReviewSummary {
  id: string;
  status: string;
  escalation_reason: string;
  ai_recommended_action: string | null;
  ai_recommended_amount_cents: number | null;
  final_approved_amount_cents: number | null;
  operator_notes: string | null;
  authorization_consumed: boolean;
  created_at: string;
  decided_at: string | null;
}

export interface RefundTransactionSummary {
  id: string;
  order_id: string;
  idempotency_key: string;
  amount_cents: number;
  currency: string;
  authorization_source: string;
  status: string;
  created_at: string;
}

export interface CustomerMessageSummary {
  id: string;
  idempotency_key: string;
  template_name: string;
  recipient_email: string;
  subject: string;
  delivery_status: string;
  sent_at: string;
}

export interface InvestigationDetailResponse {
  case: RefundCaseResponse;
  extracted_entities: Record<string, unknown> | null;
  ai_recommendation: Record<string, unknown> | null;
  risk_assessments: RiskAssessmentSummary[];
  human_reviews: HumanReviewSummary[];
  transactions: RefundTransactionSummary[];
  messages: CustomerMessageSummary[];
}

export interface WorkflowStatusResponse {
  case_id: string;
  case_status: string;
  thread_id: string;
  latest_run_id: string | null;
  workflow_status: string;
  step_count: number;
  retry_count: number;
  error_message: string | null;
}

export interface AgentRunResponse {
  id: string;
  case_id: string;
  thread_id: string;
  status: string;
  step_count: number;
  retry_count: number;
  node_trace: Array<{
    node: string;
    status: string;
    timestamp: string;
  }>;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface ReviewQueueItem {
  review_id: string;
  case_id: string;
  case_number: string;
  case_status: string;
  priority: "low" | "medium" | "high" | "critical";
  category: string | null;
  requested_amount_cents: number | null;
  currency: string;
  review_status: string;
  escalation_reason: string;
  escalated_to_role: string | null;
  assigned_to: string | null;
  risk_score: number | null;
  risk_tier: "low" | "medium" | "high" | "critical" | null;
  ai_recommended_action: string | null;
  version: number;
  created_at: string;
}

export interface ReviewQueueResponse {
  items: ReviewQueueItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ReviewEventDTO {
  id: string;
  review_id: string;
  case_id: string;
  actor_id: string | null;
  action: string;
  previous_status: string;
  new_status: string;
  reason: string | null;
  notes: string | null;
  created_at: string;
}

export interface ReviewDetailResponse {
  review_id: string;
  review_status: string;
  escalation_reason: string;
  escalated_to_role: string | null;
  assigned_to: string | null;
  decided_by: string | null;
  decision_reason: string | null;
  operator_notes: string | null;
  final_approved_amount_cents: number | null;
  authorization_consumed: boolean;
  version: number;
  created_at: string;
  decided_at: string | null;
  case: Record<string, unknown>;
  customer: Record<string, unknown> | null;
  order: Record<string, unknown> | null;
  ai_classification: Record<string, unknown> | null;
  ai_recommendation: Record<string, unknown> | null;
  policy_evidence: Array<Record<string, unknown>>;
  risk_assessment: Record<string, unknown> | null;
  deterministic_authorization_decision: Record<string, unknown> | null;
  review_events: ReviewEventDTO[];
  transactions: Array<Record<string, unknown>>;
  audit_history: Array<Record<string, unknown>>;
}

export interface ReviewActionResponse {
  review_id: string;
  case_id: string;
  review_status: string;
  case_status: string;
  workflow_status: string;
  version: number;
  idempotent_replay: boolean;
  final_approved_amount_cents: number | null;
}

export interface PolicyResponse {
  id: string;
  slug: string;
  title: string;
  category: string;
  version: string;
  content: string;
  metadata: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
}

export interface PolicySearchResult {
  policy: PolicyResponse;
  score: number;
  passage: string | null;
}

export interface PolicySearchResponse {
  retrieval_mode: string;
  query: string;
  results: PolicySearchResult[];
}

export interface CurrencyAmountBreakdown {
  currency: string;
  total_amount_cents: number;
  transaction_count: number;
}

export interface OverviewAnalyticsResponse {
  total_cases: number;
  approved_cases: number;
  rejected_cases: number;
  pending_human_reviews: number;
  completed_investigations: number;
  failed_investigations: number;
  auto_authorized_count: number;
  human_reviewed_count: number;
  simulated_refund_totals_by_currency: CurrencyAmountBreakdown[];
  avg_investigation_duration_seconds: number | null;
}

export interface RefundAnalyticsResponse {
  counts_by_status: Record<string, number>;
  amounts_by_currency: CurrencyAmountBreakdown[];
  trends_over_time: Array<{
    date: string;
    currency: string;
    transaction_count: number;
    total_amount_cents: number;
  }>;
  successful_refunds: number;
  failed_refund_attempts: number;
}

export interface RiskAnalyticsResponse {
  low_count: number;
  medium_count: number;
  high_count: number;
  critical_count: number;
  distribution_over_time: Array<{
    date: string;
    risk_tier: string;
    count: number;
  }>;
  human_review_rate_by_risk: Array<{
    risk_tier: string;
    total_cases: number;
    escalated_cases: number;
    human_review_rate: number;
  }>;
}

export interface InvestigationAnalyticsResponse {
  total_runs: number;
  completed_runs: number;
  failed_runs: number;
  interrupted_runs: number;
  success_rate: number;
  avg_duration_seconds: number | null;
  status_distribution: Record<string, number>;
  recorded_error_count: number;
}

export interface ReviewAnalyticsResponse {
  pending_reviews: number;
  completed_reviews: number;
  avg_review_duration_seconds: number | null;
  approved_count: number;
  rejected_count: number;
  escalated_count: number;
  reviewer_workload: Array<{
    reviewer_id: string;
    decided_count: number;
  }>;
}

export interface AuditLogEntryDTO {
  seq_id: number;
  event_id: string;
  case_id: string | null;
  actor_type: string;
  actor_id: string;
  actor_role: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  details: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogEntryDTO[];
  total: number;
  limit: number;
  offset: number;
}

export interface UserListResponse {
  items: UserProfile[];
  total: number;
  limit: number;
  offset: number;
}
