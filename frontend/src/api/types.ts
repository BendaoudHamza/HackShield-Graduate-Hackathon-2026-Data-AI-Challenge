/**
 * API types. They mirror the backend Pydantic models (`backend/vericlaim/schemas`,
 * `api/claims.py`, `api/reference.py`, `orchestrator/summary.py`, `storage/repository.py`).
 * Keep both sides in sync when a schema changes.
 */

export type CoverageDecision = "covered" | "not_covered" | "undetermined";
export type Route = "automatic" | "human_review" | "fraud_review";
export type FraudRisk = "low" | "medium" | "high" | "unknown";
export type ErrorState =
  | "invalid_input"
  | "low_quality"
  | "extraction_failed"
  | "citation_invalid"
  | "needs_human_review";
export type SourceType = "form" | "image" | "pdf" | "audio" | "contract";
export type ConsistencyStatus = "consistent" | "ambiguous" | "inconsistent";
export type StepStatus = "ok" | "failed" | "timeout" | "skipped";

export interface Evidence {
  evidence_id: string;
  source_type: SourceType;
  source_ref?: string | null;
  claim: string;
  confidence: number;
  attributes: Record<string, unknown>;
}

export interface EvidenceStore {
  claim_id: string;
  domain: "auto";
  evidences: Evidence[];
  fraud: { score: number; signals: string[] };
  consistency: { status: ConsistencyStatus; issues: string[] };
}

export interface Statement {
  text: string;
  evidence_ids: string[];
}

export interface Decision {
  claim_id: string;
  coverage_decision: CoverageDecision;
  route: Route;
  fraud_risk: FraudRisk;
  statements: Statement[];
  clause_ids: string[];
  eligible_amount_eur: number | null;
  confidence: number;
}

export interface Letter {
  claim_id: string;
  language: "fr" | "en";
  subject: string;
  body: string;
  cited_evidence_ids: string[];
}

export interface ErrorRecord {
  state: ErrorState;
  source: string;
  message: string;
}

export interface LLMUsage {
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
}

export interface TraceStep {
  name: string;
  status: StepStatus;
  started_at: string;
  latency_ms: number;
  attempts: number;
  used_fallback: boolean;
  usage: LLMUsage | null;
  error_state: ErrorState | null;
  message: string | null;
}

export interface ClaimTrace {
  trace_id: string;
  claim_id: string;
  started_at: string;
  finished_at: string | null;
  steps: TraceStep[];
}

export interface Contradiction {
  code: string;
  severity: "minor" | "major";
  message: string;
  evidence_ids: string[];
}

export interface FraudSignal {
  code: string;
  weight: number;
  message: string;
  evidence_ids: string[];
}

export interface ClaimResult {
  claim_id: string;
  evidence_store: EvidenceStore | null;
  decision: Decision | null;
  letter: Letter | null;
  errors: ErrorRecord[];
  trace: ClaimTrace;
  contradictions: Contradiction[];
  fraud_signals: FraudSignal[];
  arbiter_method: "llm" | "rules" | null;
  rule_decision: Decision | null;
  guardrails_applied: string[];
  letter_method: "template" | "llm" | null;
}

export interface DecisionSummary {
  claim_id: string;
  decision: CoverageDecision;
  route: Route;
  fraud_score: number | null;
  fraud_risk: FraudRisk | null;
  fraud_signals: string[];
  eligible_amount_eur: number | null;
  citations: string[];
  clause_ids: string[];
  confidence: number | null;
  needs_human_review: boolean;
  explanation: string;
  error_states: ErrorState[];
  trace_id: string;
}

export interface ClaimRunResponse {
  stored: boolean;
  run_id: number | null;
  summary: DecisionSummary;
  result: ClaimResult;
}

export interface StoredRun {
  run_id: number;
  claim_id: string;
  trace_id: string;
  created_at: string;
  coverage_decision: CoverageDecision | null;
  route: Route;
  fraud_risk: FraudRisk | null;
  fraud_score: number | null;
  eligible_amount_eur: number | null;
  error_states: ErrorState[];
}

export interface CaseInfo {
  claim_id: string;
  source: "synthetic" | "sample";
  incident_type: string | null;
  description: string;
}

export interface PolicyInfo {
  policy_id: string;
  product: string | null;
  coverage: string[];
  deductible_eur: number;
  effective_from: string | null;
  effective_to: string | null;
}

export interface Health {
  status: "ok" | "degraded";
  version: string;
  llm: { enabled: boolean; configured: boolean; model: string };
  resources: Record<string, boolean>;
}

export interface ReportInfo {
  name: string;
  split: string;
  mode: string;
  fault: string;
  blind: boolean;
  cases: number;
  decision_accuracy: number;
  routing_accuracy: number;
  exact_match: number;
  unsafe_payments: number;
}

export interface BinaryScores {
  positive: string;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
}

export interface EvalMetrics {
  cases: number;
  crashed: number;
  decision_accuracy: number;
  routing_accuracy: number;
  risk_accuracy: number | null;
  clause_recall: number;
  amount_accuracy: number | null;
  exact_match: number;
  route_rates: Record<string, number>;
  fraud: BinaryScores;
  route_confusion: Record<string, Record<string, number>>;
  decision_confusion: Record<string, Record<string, number>>;
  valid_citation_rate: number | null;
  unsafe_payments: number;
  latency_ms: { mean: number; p50: number; p95: number; max: number };
  cost_usd_mean: number;
  per_perturbation: Record<string, { cases: number; exact: number; decision: number; route: number }>;
}

export interface CaseOutcome {
  claim_id: string;
  perturbation: string;
  expected_decision: CoverageDecision;
  expected_route: Route;
  decision: CoverageDecision | null;
  route: Route;
  fraud_score: number | null;
  required_clauses: string[];
  clauses: string[];
  expected_amount: number | null;
  amount: number | null;
  error_states: string[];
}

export interface EvalReport {
  config: {
    split: string;
    dataset: string;
    seed: number | null;
    mode: string;
    model: string | null;
    retrieval: string;
    fault: string;
    commit: string | null;
    started_at: string;
  };
  metrics: EvalMetrics;
  outcomes: CaseOutcome[];
}
