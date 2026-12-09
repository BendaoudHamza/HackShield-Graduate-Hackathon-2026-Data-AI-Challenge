// Mirrors contracts/evidence-store.schema.json and docs/SHARED_INTERFACE_V1.md.
// Developer A owns the schema; update these types only after a shared contract change.

export type SourceType = "form" | "image" | "pdf" | "audio" | "contract";

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export interface Evidence {
  evidence_id: string;
  source_type: SourceType;
  source_ref?: string;
  claim: string;
  confidence: number;
  // v1 observations carry field, value and extraction_method. Legacy records
  // (such as the organizer's sample store) may carry arbitrary keys only.
  attributes?: { [key: string]: JsonValue };
}

export interface FraudSignalDetail {
  signal_id: string;
  type: string;
  severity: "low" | "medium" | "high";
  score_contribution: number;
  description: string;
  evidence_ids: string[];
}

export interface EvidenceStore {
  schema_version?: number;
  claim_id: string;
  domain: "auto";
  evidences: Evidence[];
  fraud: {
    score: number;
    signals: string[];
    signal_details?: FraudSignalDetail[] | null;
  };
  consistency: {
    status: "consistent" | "ambiguous" | "inconsistent";
    issues: string[];
  };
}

// GET /api/v1/claims/{id}/fraud (docs/PHASE3.md). Developer A owns this shape.
export interface FraudIndicator extends FraudSignalDetail {
  group?: string;
  recommended_action?: string;
  historical_evidence?: { claim_id: string; evidence_id: string }[];
}

export interface FraudAssessment {
  claim_id: string;
  score: number | null; // null = unassessed
  band?: "low" | "elevated" | "high" | null;
  assessment_status: string; // "assessed" | "partial" | ...
  signals: string[];
  signal_details: FraudIndicator[];
  rule_version?: string;
  thresholds?: { elevated: number; high: number };
  semantic_status?: string;
  historical_similarity_status?: string;
  duration_ms?: number;
}

// GET /api/v1/claims/{id}/graph: React Flow nodes and edges.
export type GraphNodeKind =
  | "claim"
  | "evidence"
  | "document"
  | "vehicle_identifier"
  | "fraud_indicator"
  | "historical_claim"
  | "policy_clause";

export interface GraphNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  data: { kind: GraphNodeKind | string; label: string; [key: string]: JsonValue | undefined };
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  data: { kind: string; basis: string };
}

export interface InvestigationGraph {
  claim_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ClaimSummary {
  claim_id: string;
  origin: "mock" | "live";
  label: string;
}

// Phase 4 automated recommendation (backend/claimshield/decisions.py). Developer A owns this shape.
export interface Decision {
  claim_id: string;
  decision: "covered" | "not_covered" | "undetermined";
  route: "automatic" | "human_review" | "fraud_review";
  fraud_score: number | null;
  fraud_signals: string[];
  confidence: number | null;
  evidence_completeness: number | null;
  needs_human_review: boolean;
  financials: {
    repair_amount_eur: number | null;
    deductible_eur: number | null;
    eligible_amount_eur: number | null;
  };
  citations: string[];
  applicable_clauses: string[];
  explanation: string;
  missing_documents: string[];
  recommended_actions: string[];
}

// Phase 5 review workflow (docs/PHASE5.md).
export type ReviewAction = "approve" | "decline" | "request_evidence" | "escalate";
export type Disposition = "covered" | "not_covered" | "missing" | "investigation" | "undetermined";

export const REQUESTABLE_FIELDS = [
  "policy_id",
  "applicable_policy",
  "incident_description",
  "incident_type",
  "incident_date",
  "vehicle_damage",
  "repair_amount_eur",
  "policy_clause",
] as const;
export type RequestableField = (typeof REQUESTABLE_FIELDS)[number];

// One decision version: "automated" for a processing run, otherwise a reviewer action.
export interface DecisionVersion {
  claim_id: string;
  version: number;
  evidence_version: number;
  job_id: string | null;
  actor: string | null;
  action: ReviewAction | "automated";
  at: string | null;
  detail: {
    justification?: string;
    citations?: string[];
    requested_fields?: RequestableField[];
    [key: string]: JsonValue | undefined;
  } | null;
}

// GET /api/v1/claims/{id}/review
export interface ReviewState extends DecisionVersion {
  disposition: Disposition;
  automated_recommendation: Decision;
  eligible_amount_eur: string | number | null;
}

// GET /api/v1/reviews/queue
export interface QueueItem {
  claim_id: string;
  version: number;
  priority: "high" | "normal";
  reason: string;
  action: ReviewAction | "automated";
}

// GET /api/v1/analytics (docs/PHASE6.md, backend/claimshield/operations.py). Developer A owns this shape.
// Decimal amounts arrive as strings; null means unknown, never zero.
export interface AgentStats {
  checkpoint_hits: number;
  calls: number;
  success: number;
  partial: number;
  failed: number;
  skipped: number;
  retries: number;
  total_ms: number;
  success_rate: number | null;
  failure_rate: number | null;
}

export interface ModelUsage {
  duration_ms: number;
  calls_reporting_input_tokens: number;
  calls_reporting_output_tokens: number;
  invocations: number;
  retries: number;
  failures: number;
  circuit_open: number;
  unfinished: number;
  input_tokens_reported: number;
  output_tokens_reported: number;
  estimated_known_usd: string;
  unpriced_calls: number;
}

export interface Analytics {
  processed_claims: number;
  decision_distribution: Record<string, number>;
  route_rates: Record<string, number | null>;
  fraud_risk_distribution: Record<string, number>;
  daily_first_completions: Record<string, number>;
  completed_runs: number;
  failed_runs: number;
  average_processing_ms: number | null;
  p95_processing_ms: number | null;
  agent_stats: Record<string, AgentStats>;
  review_workload: Record<string, number>;
  model_usage: Record<string, Record<string, Record<string, ModelUsage>>>;
  estimated_processing_usd: string | null;
  processing_unpriced_calls: number;
  fallback_events: Record<string, number>;
  fraud_cache_hits: number;
}

// POST/GET /api/v1/claims/{id}/chat (docs/PHASE5.md). Answers are server-authored text
// with citations from the displayed decision version; render them as plain text.
export type ChatLanguage = "en" | "fr" | "ar";

export interface ChatResponse {
  claim_id: string;
  version: number;
  language: ChatLanguage;
  answer: string;
  citations: string[];
  topic: string;
  mode: string; // offline | gemini | provider_fallback | model_output_rejected
  sources: { evidence_id: string; source_type: string; source_ref: string | null; field: string | null }[];
  clause_excerpts: { clause_id: string; text: string; evidence_id: string }[];
  follow_ups: string[];
}

export interface ChatTurn {
  question: string;
  response: ChatResponse;
  validation?: string;
}

// POST /api/v1/claims/{id}/counterfactuals (docs/PHASE5.md). Hypothetical only:
// settlement_authorized is always false. Decimal amounts arrive as strings.
export interface CoverageAssessment {
  decision: "covered" | "not_covered" | "undetermined";
  route?: string;
  reason: string;
  citations: string[];
  applicable_clauses: string[];
  missing: string[];
  calculation: Record<string, string | number | null>;
}

export interface CounterfactualResult {
  version: number;
  baseline: CoverageAssessment;
  baseline_route: string;
  review_action: string;
  blocking_conditions: {
    missing: string[];
    unreliable_assets: string[];
    contradictions: string[];
    risk_band: string | null;
    risk_status: string | null;
  };
  verification_steps: JsonValue[];
  verified_inputs: Record<string, string[]>;
  signal_support: { type: string; evidence_ids: string[] }[];
  assumptions: Record<string, JsonValue>;
  hypothetical_coverage: CoverageAssessment;
  settlement_authorized: false;
}

// GET /api/v1/claims/{id}/letter (docs/PHASE5.md): customer-facing text from approved
// localized paragraphs. Excludes reviewer notes, risk scores and confidential indicators.
export interface CustomerLetter {
  claim_id: string;
  version: number;
  language: ChatLanguage;
  category: string; // covered | not_covered | missing | investigation
  body: string;
  mode: string; // template | gemini
  model: string | null;
}

// GET /api/v1/claims/{id}/audit: append-only investigation events.
export interface AuditEvent {
  id: number;
  version: number | null;
  actor: string;
  at: string;
  kind: string;
  detail: { [key: string]: JsonValue };
}
